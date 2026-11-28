"""Link the inventory reward adapter into the matching 32-bit ACT12 server."""

import hashlib
import os
from pathlib import Path
import struct
import subprocess
from tempfile import TemporaryDirectory


SERVER_SHA256 = 'bf14be43200cc9e5952822e2a2ea954f8f7c04281760775fd6a1a5f16d1c8779'
METADATA_ID = 0x70000000
NO_ABILITY = 0xFFFFFFFF
REWARD_HANDLER = 0x780E20
ORIGINAL_REWARD = bytes.fromhex('8b 16 8d 85 84 fe ff ff')
NATIVE_FUNCTIONS = {
    'NativeSpecialReward': 0x77C970,
    'NativeItemReward': 0x67C4B0,
    'NativeTime': 0x862E6D,
    'NativeRegularReward': 0x780E28,
    'NativeNextReward': 0x780E64,
    'NativeInvalidReward': 0x780FF1,
}


def find_assembler():
    installer = Path(os.environ['ProgramFiles(x86)']) / 'Microsoft Visual Studio' / 'Installer' / 'vswhere.exe'
    paths = subprocess.check_output([
        str(installer), '-latest', '-products', '*', '-requires', 'Microsoft.VisualStudio.Component.VC.Tools.x86.x64',
        '-find', r'VC\Tools\MSVC\**\bin\Hostx64\x86\ml.exe',
    ], text=True).splitlines()
    if not paths:
        raise ValueError('Install the x86 Visual Studio C++ build tools to build the gift reward adapter.')
    return Path(paths[0])


def assemble(assembler):
    with TemporaryDirectory() as folder:
        obj = Path(folder) / 'gift_rewards.obj'
        subprocess.run([str(assembler), '/nologo', '/c', '/coff', f'/Fo{obj}',
                        str(Path(__file__).with_name('gift_rewards.asm'))], check=True, cwd=folder)
        return obj.read_bytes()


def link_adapter(obj, address):
    machine, count, _, symbols, num_symbols, optional, _ = struct.unpack_from('<HHIIIHH', obj)
    if machine != 0x14C or optional:
        raise ValueError('Expected an x86 COFF object.')
    sections = [p for p in range(20, 20 + 40 * count, 40) if obj[p:p + 8].startswith(b'.text')]
    if len(sections) != 1:
        raise ValueError('Expected a single adapter code section.')
    length, start, relocations, _, rel_count = struct.unpack_from('<4IH', obj, sections[0] + 16)
    code = bytearray(obj[start:start + length])
    strings = symbols + 18 * num_symbols
    for i in range(rel_count):
        offset, symbol, kind = struct.unpack_from('<IIH', obj, relocations + 10 * i)
        if kind != 0x14:
            raise ValueError('The adapter must use relative branches.')
        name_bytes = obj[symbols + 18 * symbol:symbols + 18 * symbol + 8]
        if name_bytes[:4] == bytes(4):
            beginning = strings + struct.unpack_from('<I', name_bytes, 4)[0]
            name_bytes = obj[beginning:obj.index(0, beginning)]
        name = name_bytes.rstrip(b'\0').decode('ascii').lstrip('_')
        addend, = struct.unpack_from('<i', code, offset)
        struct.pack_into('<i', code, offset, NATIVE_FUNCTIONS[name] + addend - (address + offset + 4))
    return code


def align(value, boundary):
    return (value + boundary - 1) // boundary * boundary


def patch_server(current, entries, assembler=None):
    if hashlib.sha256(current).hexdigest() != SERVER_SHA256:
        raise ValueError('The gift reward adapter requires the matching preview.46 server with the population fix.')
    exe = bytearray(current)
    pe, = struct.unpack_from('<I', exe, 0x3C)
    section_count, = struct.unpack_from('<H', exe, pe + 6)
    optional_size, = struct.unpack_from('<H', exe, pe + 20)
    optional = pe + 24
    base, section_align, file_align = struct.unpack_from('<III', exe, optional + 28)
    code_size, = struct.unpack_from('<I', exe, optional + 4)
    address, header_size = struct.unpack_from('<II', exe, optional + 56)
    first_section = optional + optional_size
    new_section = first_section + 40 * section_count
    if new_section + 40 > header_size or any(exe[new_section:new_section + 40]) or len(exe) % file_align:
        raise ValueError('No space for the adapter section in this PE image.')

    adapter = link_adapter(assemble(assembler or find_assembler()), base + address)
    if len(adapter) % 4:
        raise ValueError('The adapter metadata must start on a word boundary.')
    adapter.extend(struct.pack('<I', len(entries)))
    for item, days, ability in entries:
        adapter.extend(struct.pack('<III', item, days, NO_ABILITY if ability is None else ability))

    _, text_addr, text_size, text_offset = struct.unpack_from('<4I', exe, first_section + 8)
    handler_offset = REWARD_HANDLER - base - text_addr
    place = text_offset + handler_offset
    if not 0 <= handler_offset <= text_size - len(ORIGINAL_REWARD) or exe[place:place + len(ORIGINAL_REWARD)] != ORIGINAL_REWARD:
        raise ValueError('Unexpected inventory reward handler.')
    exe[place:place + len(ORIGINAL_REWARD)] = b'\xe9' + struct.pack('<i', base + address - REWARD_HANDLER - 5) + b'\x90' * 3

    added = align(len(adapter), file_align)
    struct.pack_into('<8sIIIIIIHHI', exe, new_section, b'.gift', len(adapter), address, added, len(exe),
                     0, 0, 0, 0, 0x60000020)
    struct.pack_into('<H', exe, pe + 6, section_count + 1)
    struct.pack_into('<I', exe, optional + 4, code_size + added)
    struct.pack_into('<I', exe, optional + 56, align(address + len(adapter), section_align))
    exe.extend(adapter)
    exe.extend(bytes(added - len(adapter)))
    return exe
