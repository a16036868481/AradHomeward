"""Link the exact-count market planner into the verified staged ACT12 build."""

import hashlib
from pathlib import Path
import struct
import subprocess
from tempfile import TemporaryDirectory

from fix_population_settings import TEXT_FILE_OFFSET, TEXT_START, relative_branch
from patch_gift_rewards import align, find_assembler


HOOK = 0x828A54
ORIGINAL_HOOK = bytes.fromhex('8b8e88000000')
PLACEMENT_DISTANCE = (0x828016, 0x8280ED, 0x828217, 0x8282A0)
PREFERRED_DISTANCE = bytes.fromhex('ff7774')
MINIMUM_DISTANCE = bytes.fromhex('6a3c90')
SECTION = b'.market\0'
NATIVE = {'PackStallPositions': 0x82E960, 'ClearVector': 0x4EFB30, 'ClearString': 0x4DA030}


def place(address):
    return address - TEXT_START + TEXT_FILE_OFFSET


def image_layout(exe):
    pe, = struct.unpack_from('<I', exe, 0x3C)
    count, = struct.unpack_from('<H', exe, pe+6)
    optional = pe+24
    length, = struct.unpack_from('<H', exe, pe+20)
    section = optional+length+count*40
    return pe, count, optional, section


def hook(address):
    return relative_branch(b'\xe8', HOOK, address) + b'\x90'


def expected_code(exe, patches):
    for address, expected in patches:
        begin = place(address)
        if exe[begin:begin+len(expected)] != expected:
            raise ValueError(f'Unexpected ACT12 market code at {address:#x}.')


def strip_adapter(current):
    pe, count, optional, after = image_layout(current)
    last = after-40
    if current[last:last+8] != SECTION:
        return current
    size, address, padded, raw = struct.unpack_from('<4I', current, last+8)
    base, = struct.unpack_from('<I', current, optional+28)
    code_size, = struct.unpack_from('<I', current, optional+4)
    if size == 0 or size > padded or raw+padded != len(current) or raw <= after or code_size < padded:
        raise ValueError('Unexpected ACT12 market section.')
    expected_code(current, [(HOOK, hook(base+address)), *((at, MINIMUM_DISTANCE) for at in PLACEMENT_DISTANCE)])
    exe = bytearray(current[:raw])
    exe[place(HOOK):place(HOOK)+len(ORIGINAL_HOOK)] = ORIGINAL_HOOK
    for at in PLACEMENT_DISTANCE:
        exe[place(at):place(at)+3] = PREFERRED_DISTANCE
    exe[last:after] = bytes(40)
    struct.pack_into('<H', exe, pe+6, count-1)
    struct.pack_into('<I', exe, optional+4, code_size-padded)
    struct.pack_into('<I', exe, optional+56, address)
    return bytes(exe)


def assemble(address):
    # The same build tools already assemble the native gift package adapter.
    assembler = find_assembler()
    source = Path(__file__).with_name('market_stalls.asm')
    with TemporaryDirectory() as folder:
        target = Path(folder)/'market_stalls.obj'
        subprocess.run([str(assembler), '/nologo', '/c', '/coff', f'/Fo{target}', str(source)], check=True, cwd=folder)
        obj = target.read_bytes()

    machine, count, _, symbols, symbol_count, optional, _ = struct.unpack_from('<HHIIIHH', obj)
    sections = [pos for pos in range(20,20+count*40,40) if obj[pos:pos+8].startswith(b'.text')]
    if machine != 0x14C or optional or len(sections) != 1:
        raise ValueError('Expected one x86 market code section.')
    length, raw, rel, _, rel_count = struct.unpack_from('<4IH', obj, sections[0]+16)
    code = bytearray(obj[raw:raw+length])
    strings = symbols+18*symbol_count
    for index in range(rel_count):
        offset, symbol, kind = struct.unpack_from('<IIH', obj, rel+10*index)
        if kind != 0x14 or offset+4 > len(code):
            raise ValueError('Unexpected relocation in the market code.')
        name = obj[symbols+18*symbol:symbols+18*symbol+8]
        if name[:4] == bytes(4):
            pos = strings+struct.unpack_from('<I', name,4)[0]
            name = obj[pos:obj.index(0,pos)]
        target = NATIVE[name.rstrip(b'\0').decode('ascii').lstrip('_')]
        addend, = struct.unpack_from('<i',code,offset)
        struct.pack_into('<i',code,offset,target+addend-(address+offset+4))
    return code


def install_adapter(current):
    expected_code(current, [(HOOK, ORIGINAL_HOOK), *((at, PREFERRED_DISTANCE) for at in PLACEMENT_DISTANCE)])
    pe, count, optional, section = image_layout(current)
    base, section_align, file_align = struct.unpack_from('<III', current, optional+28)
    address, header_size = struct.unpack_from('<II', current, optional+56)
    if section+40 > header_size or any(current[section:section+40]) or len(current)%file_align:
        raise ValueError('No header space for the native market code.')

    code = assemble(base+address)
    exe = bytearray(current)
    for at in PLACEMENT_DISTANCE:
        exe[place(at):place(at)+3] = MINIMUM_DISTANCE
    exe[place(HOOK):place(HOOK)+len(ORIGINAL_HOOK)] = hook(base+address)
    padded = align(len(code), file_align)
    struct.pack_into('<8sIIIIIIHHI',exe,section,SECTION,len(code),address,padded,len(exe),0,0,0,0,0x60000020)
    code_size, = struct.unpack_from('<I',exe,optional+4)
    struct.pack_into('<H',exe,pe+6,count+1)
    struct.pack_into('<I',exe,optional+4,code_size+padded)
    struct.pack_into('<I',exe,optional+56,align(address+len(code),section_align))
    exe.extend(code)
    exe.extend(bytes(padded-len(code)))
    if strip_adapter(exe) != current:
        raise ValueError('Market code could not be verified against its base.')
    return bytes(exe)
