"""Collapse repeated NPC supply in the native public auction query before paging."""
import hashlib
import struct

from patch_market_stalls import image_layout, place
from patch_gift_rewards import align

SECTION = b'.auction'
POINTER = 0x84A138
LENGTH = 0x84A133
ORIGINAL_POINTER = struct.pack('<I', 0x954C40)
ORIGINAL_SQL_HASH = 'aadb5c7844d97b68912df4ad92f627b8b232dc870b82100e70c2df66d654dc14'
# Keep the native row decoder, item encoding, bids and transaction handlers.
# This shared FROM clause feeds both COUNT and the paged native public browse.
# Personal listings/bids use a separate query. Preserve their original behavior.
SQL = (
    ' FROM auction_escrow a LEFT JOIN auction_catalog_cache c ON c.item=a.item '
    'JOIN characters seller ON seller.character_id=a.seller '
    'WHERE a.closed=0 AND a.deadline>? AND (a.expires_at=0 OR a.expires_at>?) '
    'AND (a.attr&31) BETWEEN ? AND ? '
    'AND (a.bidder<>0 OR NOT EXISTS '
    "(SELECT 1 FROM fake_market_bots b WHERE b.character_id=a.seller AND b.bot_key='auction_wholesaler') "
    'OR a.id=(SELECT min(d.id) FROM auction_escrow d WHERE d.seller=a.seller AND d.item=a.item '
    'AND d.attr=a.attr AND d.enhance_type=a.enhance_type AND d.enhance_value=a.enhance_value '
    'AND d.enchant_card=a.enchant_card AND d.sealed=a.sealed AND d.durability=a.durability '
    'AND d.bid=a.bid AND d.buyout=a.buyout AND d.count=a.count AND d.bidder=0 '
    'AND d.closed=0 AND d.deadline>unixepoch() AND (d.expires_at=0 OR d.expires_at>unixepoch()))) '
).encode('ascii') + b'\0'


def strip_auction(current):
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
            or current[place(LENGTH):place(LENGTH)+4] != struct.pack('<I',len(SQL)-1)
            or current[place(POINTER):place(POINTER)+4] != struct.pack('<I',base+address)):
        raise ValueError('Unexpected native auction catalog section.')
    result = bytearray(current[:raw])
    result[place(POINTER):place(POINTER)+4] = ORIGINAL_POINTER
    result[place(LENGTH):place(LENGTH)+4] = struct.pack('<I',233)
    result[last:after] = bytes(40)
    struct.pack_into('<H',result,pe+6,count-1)
    struct.pack_into('<I',result,optional+8,data_size-padded)
    struct.pack_into('<I',result,optional+56,address)
    return bytes(result)


def install_auction(current):
    current = strip_auction(current)
    if current[place(POINTER):place(POINTER)+4] != ORIGINAL_POINTER:
        raise ValueError('Unexpected native auction SQL pointer.')
    if current[place(LENGTH):place(LENGTH)+4] != struct.pack('<I',233):
        raise ValueError('Unexpected native auction SQL length.')
    start = 0x553840
    if hashlib.sha256(current[start:current.index(0,start)]).hexdigest() != ORIGINAL_SQL_HASH:
        raise ValueError('Unexpected native auction row query.')
    pe, count, optional, section = image_layout(current)
    base, section_align, file_align = struct.unpack_from('<III',current,optional+28)
    address, header_size = struct.unpack_from('<II',current,optional+56)
    if section+40>header_size or any(current[section:section+40]) or len(current)%file_align:
        raise ValueError('No header space for native auction data.')
    padded = align(len(SQL),file_align)
    result = bytearray(current)
    result[place(POINTER):place(POINTER)+4] = struct.pack('<I',base+address)
    result[place(LENGTH):place(LENGTH)+4] = struct.pack('<I',len(SQL)-1)
    struct.pack_into('<8sIIIIIIHHI',result,section,SECTION,len(SQL),address,padded,len(result),0,0,0,0,0x40000040)
    data_size, = struct.unpack_from('<I',result,optional+8)
    struct.pack_into('<H',result,pe+6,count+1)
    struct.pack_into('<I',result,optional+8,data_size+padded)
    struct.pack_into('<I',result,optional+56,align(address+len(SQL),section_align))
    result += SQL + bytes(padded-len(SQL))
    if strip_auction(result) != current:
        raise ValueError('Native auction data did not round-trip.')
    return bytes(result)
