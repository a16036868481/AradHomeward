"""Allow equipment recipe ingredients while retaining native atomic crafting."""
import hashlib
import struct

from patch_market_stalls import image_layout, place
from patch_gift_rewards import align

SECTION = b'.craft\0\0'
POINTER = 0x66F527
ORIGINAL_POINTER = struct.pack('<I', 0x938298)
ORIGINAL_SQL_OFFSET = 0x536E98
ORIGINAL_SQL_HASH = '51672bdce451b2f1dbbff19b6d4326861c01b2a82708e6461ff914e20ff6b2a9'
# ResolveItemDefinition's Valid and Space checks, count overflow checks and
# native TradeItems transaction remain. Equipment titles are legitimate PVF
# recipe materials too; they must not fail only because Stackable is false.
MATERIAL_PATCHES = ((place(0x779C55), bytes.fromhex('0f 84 f2 00 00 00'), b'\x90' * 6),)

# Native material costs already exclude equipped/expired items. Also honor the
# same active lock table used by ordinary item operations. Failed selection or
# an output bag without space rolls the entire native transaction back.
SQL = (
    'SELECT i.slot_index,i.item_count FROM character_items i WHERE i.character_id=?1 '
    'AND i.item_space=0 AND i.item_key=?2 AND i.slot_index BETWEEN 3 AND 231 '
    'AND i.item_count>0 AND (i.expires_at=0 OR i.expires_at>unixepoch()) '
    'AND NOT EXISTS(SELECT 1 FROM character_item_locks l WHERE l.character_id=i.character_id '
    'AND l.item_space=i.item_space AND l.slot_index=i.slot_index '
    'AND (l.unlock_at=0 OR l.unlock_at>unixepoch())) ORDER BY i.slot_index;'
).encode('ascii') + b'\0'


def strip_crafting(current):
    pe, count, optional, after = image_layout(current)
    last = after - 40
    if current[last:last+8] != SECTION:
        return current
    size, address, padded, raw = struct.unpack_from('<4I', current, last+8)
    base, = struct.unpack_from('<I', current, optional+28)
    data_size, = struct.unpack_from('<I', current, optional+8)
    if (size != len(SQL) or padded < size or raw+padded != len(current)
            or current[raw:raw+size] != SQL or any(current[raw+size:])
            or data_size < padded
            or current[place(POINTER):place(POINTER)+4] != struct.pack('<I',base+address)):
        raise ValueError('Unexpected native crafting data section.')
    result = bytearray(current[:raw])
    result[place(POINTER):place(POINTER)+4] = ORIGINAL_POINTER
    result[last:after] = bytes(40)
    struct.pack_into('<H',result,pe+6,count-1)
    struct.pack_into('<I',result,optional+8,data_size-padded)
    struct.pack_into('<I',result,optional+56,address)
    return bytes(result)


def install_crafting(current):
    current = strip_crafting(current)
    if current[place(POINTER):place(POINTER)+4] != ORIGINAL_POINTER:
        raise ValueError('Unexpected native material query pointer.')
    start = ORIGINAL_SQL_OFFSET
    if hashlib.sha256(current[start:current.index(0,start)]).hexdigest() != ORIGINAL_SQL_HASH:
        raise ValueError('Unexpected native material cost query.')
    pe, count, optional, section = image_layout(current)
    base, section_align, file_align = struct.unpack_from('<III',current,optional+28)
    address, header_size = struct.unpack_from('<II',current,optional+56)
    if section+40 > header_size or any(current[section:section+40]) or len(current)%file_align:
        raise ValueError('No header space for native crafting data.')
    padded = align(len(SQL),file_align)
    result = bytearray(current)
    result[place(POINTER):place(POINTER)+4] = struct.pack('<I',base+address)
    struct.pack_into('<8sIIIIIIHHI',result,section,SECTION,len(SQL),address,padded,len(result),0,0,0,0,0x40000040)
    data_size, = struct.unpack_from('<I',result,optional+8)
    struct.pack_into('<H',result,pe+6,count+1)
    struct.pack_into('<I',result,optional+8,data_size+padded)
    struct.pack_into('<I',result,optional+56,align(address+len(SQL),section_align))
    result += SQL + bytes(padded-len(SQL))
    if strip_crafting(result) != current:
        raise ValueError('Native crafting data did not round-trip.')
    return bytes(result)
