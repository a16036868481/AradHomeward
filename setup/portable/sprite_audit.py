"""Static ANI and script references in the ACT12 resource tree."""
from collections import Counter
import re
import struct


def selectors(data):
    """Follow the legacy ANI name table and per-frame image selector.
    An image-less (0xffff) frame omits the second word. Unknown attributes
    must fail the audit instead of shifting the rest of the frame stream.
    """
    if data.startswith(b'[') and b'[FRAME MAX]' in data:
        for name, index in re.findall(rb'(?i)\[image\]\s*\x60([^\x60]+\.img)\x60\s+(\d+)', data):
            yield name.decode('cp949').lower().replace('\\', '/'), int(index), None
        return
    offset = 0

    def take(fmt):
        nonlocal offset
        result, = struct.unpack_from('<' + fmt, data, offset)
        offset += struct.calcsize('<' + fmt)
        return result

    def attributes():
        nonlocal offset
        widths = {0: 1, 1: 1, 3: 2, 7: 8, 8: 4, 9: 4, 10: 1, 12: 4, 13: 2,
                  17: 0, 18: 15, 23: 4, 24: 2, 25: 0, 26: 4, 27: 8, 28: 2}
        for _ in range(take('H')):
            tag = take('H')
            if tag == 11:
                effect = take('H')
                if effect > 6:
                    raise ValueError(('Unknown effect', effect))
                if effect == 6:
                    offset += 4
                if effect == 5:
                    offset += 3
            elif tag == 16:
                size = take('I')
                offset += size
            else:
                offset += widths[tag]

    frames = take('H')
    names = []
    for _ in range(take('H')):
        length = take('I')
        if not 0 < length < 512:
            raise ValueError('Invalid ANI image name')
        names.append(data[offset:offset+length].decode('cp949').lower().replace('\\', '/'))
        offset += length
    attributes()
    for _ in range(frames):
        boxes = take('H')
        offset += boxes*26
        image = take('H')
        if image != 65535:
            index = take('H')
            yield names[image], index, offset - 2
        offset += 8  # origin
        attributes()
    if offset != len(data):
        raise ValueError('Unconsumed ANI bytes')


def sprite_indices(data):
    for name, index, _ in selectors(data):
        yield name, index


def resource_name(path):
    return 'sprite/' + path.replace('\\', '/').lower().strip('/').removeprefix('sprite/')


def script_images(path, text):
    # Sizes, control IDs and event timestamps are not sprite indices.
    text = re.sub(r'(?s)/\*.*?\*/|//[^\r\n]*', '', text).lower()
    if path.endswith('.ui'):
        for m in re.finditer(r'\x60([^\x60\r\n]+\.img)\x60\s*(?:\x60lineardodge\x60\s*)?(\d+)\s+([\d \t-]+)', text):
            count = int(m[2])
            for num in m[3].split()[:count]:
                if num.isdigit():
                    yield m[1], int(num)
    elif path.endswith('.tlk'):
        for name in re.findall(r'\x60([^\x60\r\n]+\.img)\x60', text):
            yield name, 0
    elif path == 'etc/effectlevel.etc':
        for name, rows in re.findall(r'\x60([^\x60]+\.img)\x60\s+\d+\s+(.*?)\[/effect file levels\]', text, re.S):
            for line in rows.splitlines():
                if line.split() and line.split()[0].isdigit():
                    yield name, int(line.split()[0])
    elif path == 'etc/dialogwindowimageindex.etc':
        for name, rows in re.findall(r'\x60([^\x60]+\.img)\x60\s+([0-9\s]+)', text):
            for line in rows.splitlines():
                if len(line.split()) == 2:
                    yield name, int(line.split()[1])
    else:
        for name, index in re.findall(r'\x60([^\x60\r\n\t]+\.img)\x60\s+(-?\d+)', text):
            if int(index) >= 0:
                yield name, int(index)


def scan(pvf):
    """Bound memory by keeping only maximum selectors and a representative anchor."""
    limits, origins, empty, totals = {}, {}, set(), Counter()
    for path in pvf.entries:
        if path.endswith('.ani'):
            data = pvf.read(path)
            totals['animations'] += 1
            if not data or data[:2] == b'\0\0':
                empty.add(path)
                continue
            for name, index, at in selectors(data):
                if '%' in name:
                    totals['equipmentLayerFrames'] += 1
                    continue
                key = resource_name(name)
                limits[key] = max(index + 1, limits.get(key, 0))
                totals['animationImages'] += 1
                if at is not None and key not in origins:
                    origins[key] = struct.unpack_from('<ii', data, at + 2)
        elif not path.startswith('sample/') and not path.endswith(('.str', '.rtf', '.key', '.exe', '.img', '.bak', '.ora', '.ani__', '.mm')):
            if b'.img' not in pvf.read(path).lower():
                continue
            for name, index in script_images(path, pvf.text(path)):
                if '%' in name or name.endswith('/.img'):
                    continue  # runtime patterns and the empty sample cutscene slot
                key = resource_name(name)
                limits[key] = max(index + 1, limits.get(key, 0))
                totals['scriptImages'] += 1
    return limits, origins, empty, totals
