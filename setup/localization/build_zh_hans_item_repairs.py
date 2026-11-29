# Copyright (c) 2026 eirros. All rights reserved.
# Custom contributions; see the project LICENSE.txt and retained third-party notices.
"""Use the trainer's reviewed item text in the Simplified Chinese game client."""

from pathlib import Path
import json
import re
import struct
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'trainer'))
from assets import Pvf
from build_item_tooltips import reviewed_korean_literal

ITEM_TEXT = re.compile(rb'\[(?:name2?|explain|flavor text)\]\s*`([^`]*)`', re.IGNORECASE)


def repair_rows(pvf, catalog):
    rows = {}
    for entry in catalog:
        path = entry['script']
        if path not in pvf.entries:
            continue
        for raw in ITEM_TEXT.findall(pvf.read(path)):
            translation = reviewed_korean_literal(raw)
            if translation is None:
                continue
            for code_page in ('gb18030', 'cp949'):
                source = raw.decode(code_page, 'replace')
                if source != translation and rows.setdefault(source, translation) != translation:
                    raise ValueError(f'Conflicting item translations in {path}')
    return rows


def pack_bytes(rows):
    result = bytearray(b'ARLP\x01\x00\x00\x00' + struct.pack('<I', len(rows)))
    for source, replacement in sorted(rows.items()):
        original = source.encode('utf-16-le')
        translation = replacement.encode('utf-16-le')
        result.extend(struct.pack('<II', len(original)//2, len(translation)//2))
        result.extend(original)
        result.extend(translation)
    return result


def main(root):
    client = Pvf(root / 'DNF60_ACT12/ACT12/Script.pvf')
    catalog = json.loads((root / 'trainer/catalog.json').read_text('utf-8'))
    rows = repair_rows(client, catalog)
    output = root / 'localization/packs/zh-Hans.arlp'
    temporary = output.with_suffix('.arlp.next')
    temporary.write_bytes(pack_bytes(rows))
    temporary.replace(output)
    print(f'Simplified Chinese item repair mappings: {len(rows)}')


if __name__ == '__main__':
    main(Path(sys.argv[1]).resolve())
