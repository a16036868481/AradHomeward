"""Apply verified item quotes before the preview.65 native stall budget is allocated."""
import argparse
import hashlib
from pathlib import Path
import struct
import sys
from tempfile import TemporaryDirectory

from patch_companion_skill_priority import assemble, link
from patch_gift_rewards import align, find_assembler
from patch_market_stalls import expected_code, image_layout, place


BASE_SHA256 = '504ab547f995703bf044a5a76b16e9282d0a88139b06c266fe0967747a89316a'
SECTION = b'.mprice\0'
HOOK = 0x82B704
ORIGINAL = bytes.fromhex('80 7f 3d 00 89 b5 80 fe ff ff')
HOOKS = ((HOOK, ORIGINAL, 'StallMarketPrice', b'\xe9'),)
CONTINUATIONS = {'NativeStallFloor': 0x82B70E, 'NativeStallBudget': 0x82B750}


def patch_server(current, prices, assembler=None):
    if hashlib.sha256(current).hexdigest() != BASE_SHA256:
        raise ValueError('The price adapter requires the verified preview.65 native server.')
    expected_code(current, ((HOOK, ORIGINAL),))
    if not prices:
        raise ValueError('No market quotes matched the current catalog.')
    data = struct.pack('<I', len(prices)) + b''.join(struct.pack('<II', *row) for row in sorted(prices.items()))
    pe, count, optional, section = image_layout(current)
    base, section_align, file_align = struct.unpack_from('<III', current, optional + 28)
    rva, header_size = struct.unpack_from('<II', current, optional + 56)
    if section+40 > header_size or any(current[section:section+40]) or len(current) % file_align:
        raise ValueError('No space for the native price adapter.')
    linked, exports = link(assemble(assembler or find_assembler(), 'market_prices'), base+rva, data,
                           hooks=HOOKS, continuations=CONTINUATIONS, data_symbol='ReferencePrices')
    size = align(len(linked), file_align)
    image = bytearray(current)
    relative = base+rva+exports['StallMarketPrice']-(HOOK+5)
    offset = place(HOOK)
    image[offset:offset+len(ORIGINAL)] = b'\xe9' + struct.pack('<i', relative) + b'\x90' * (len(ORIGINAL)-5)
    code_size, = struct.unpack_from('<I', current, optional + 4)
    struct.pack_into('<8sIIIIIIHHI', image, section, SECTION, len(linked), rva, size,
                     len(current), 0, 0, 0, 0, 0x60000020)
    struct.pack_into('<H', image, pe + 6, count + 1)
    struct.pack_into('<I', image, optional + 4, code_size + size)
    struct.pack_into('<I', image, optional + 56, align(rva + len(linked), section_align))
    return bytes(image) + linked + bytes(size-len(linked))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('server', type=Path)
    parser.add_argument('catalog', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'trainer'))
    from market_pricing import reference_prices

    prices = reference_prices(args.catalog)
    image = patch_server(args.server.read_bytes(), prices)
    with TemporaryDirectory(dir=args.output.parent) as directory:
        candidate = Path(directory) / args.output.name
        candidate.write_bytes(image)
        candidate.replace(args.output)
    print(f'{args.output}  SHA-256 {hashlib.sha256(image).hexdigest()}  quotes={len(prices)}')


if __name__ == '__main__':
    main()
