"""Build sprite repairs shared by all portable game languages."""

from pathlib import Path
import argparse
import json
import struct
import sys
import zlib

from PIL import Image, ImageEnhance

# The portable interpreter uses a ._pth file and omits the script directory.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from localize_popup_captions import Npk, digest, replace_image, write_spec


BUTTONS = 'sprite/interface/mainhud_chn.img'
NAVIGATION = 'sprite/interface/globalnavigation/'
BUTTON_STATES = 3
# The popup sprites contain the complete icons to the left of their captions.
NAVIGATION_ICONS = (
    ('myinfomenu', 0, 22, (11, 10)),
    ('communitymenu', 8, 20, (11, 12)),
    ('contentsmenu', 0, 22, (11, 12)),
    ('servicemenu', 0, 19, (11, 14)),
    ('systemmenu', 0, 22, (11, 12)),
)
BUTTON_FRAMES = len(NAVIGATION_ICONS) * BUTTON_STATES
PREVIOUS_BUTTON_PATCH = 'localization/sprites/hud-button-rims.img'
WINDOW = 'sprite/interface/windowcommon.img'
MINIMAP = 'sprite/interface/minimap.img'
SPRITE_MANIFEST = 'localization/sprites/manifest.json'
BACKING_FRAME = 172  # Used by HudMenu.h.
MINIMAP_HEADING_FRAME = 170  # Used by DungeonMinimap.h.
LORIEN_FLOOR_ROWS = 35


def center_navigation_buttons(archives, image):
    raw, frames = archives.img(image)
    if len(frames) != 18 or any(
            (f.get('w'), f.get('h'), f.get('mw'), f.get('mh'), f.get('x'), f.get('y'))
            != (13, 18, 13, 18, 0, 0) for f in frames[:BUTTON_FRAMES]):
        raise ValueError('The five navigation button sprites have an unexpected layout.')

    backings = []
    for state in range(2):
        backing = archives.image(image, state)
        # The first icon leaves a clean blue column just inside its left rim.
        # Extend that gradient across the interior and keep the original rim.
        interior = backing.crop((1, 1, 2, 17)).resize((11, 16), Image.Resampling.NEAREST)
        backing.paste(interior, (1, 1))
        backings.append(backing)

    icons = []
    for menu, index, caption_start, size in NAVIGATION_ICONS:
        source = archives.image(NAVIGATION + menu + '.img', index)
        icon = source.crop((0, 0, caption_start, source.height))
        # Ignore the outer shadow when finding the visual center of the icon.
        bounds = icon.getchannel('A').point(lambda alpha: 255 if alpha >= 96 else 0).getbbox()
        if bounds is None:
            raise ValueError(f'Missing navigation icon in {menu}.')
        icons.append(icon.crop(bounds).resize(size, Image.Resampling.BOX))

    descriptors, pixels = [], []
    for index, frame in enumerate(frames):
        if 'link' in frame:
            descriptors.append(struct.pack('<II', 17, frame['link']))
            continue
        offset = frame['offset']
        packed = raw[offset:offset + frame['length']]
        encoding, compression = frame['fmt'], frame['comp']
        if index < BUTTON_FRAMES:
            button, state = divmod(index, BUTTON_STATES)
            glyph = icons[button]
            tile = backings[int(state == 1)].copy()
            # Odd widths and even heights give equal pixel margins on both sides.
            tile.alpha_composite(glyph, ((tile.width - glyph.width) // 2, (tile.height - glyph.height) // 2))
            if state == 2:
                tile = ImageEnhance.Brightness(tile).enhance(0.76)
            encoding, compression = 16, 6
            packed = zlib.compress(tile.tobytes('raw', 'BGRA'))
        descriptors.append(struct.pack(
            '<9i', encoding, compression, frame['w'], frame['h'], len(packed),
            frame['x'], frame['y'], frame['mw'], frame['mh']))
        pixels.append(packed)
    table = b''.join(descriptors)
    flags, = struct.unpack_from('<I', raw, 20)
    return raw[:16] + struct.pack('<4I', len(table), flags, 2, len(frames)) + table + b''.join(pixels)


def append_sprite_frame(raw, tile, expected_count):
    size, flags, version, count = struct.unpack_from('<4I', raw, 16)
    if version != 2 or count != expected_count or size != 36 * count:
        raise ValueError('Unexpected layout for the shared sprite frame table.')
    packed = zlib.compress(tile.tobytes('raw', 'BGRA'))
    descriptor = struct.pack('<9i', 16, 6, tile.width, tile.height, len(packed), 0, 0, tile.width, tile.height)
    pixels = 32 + size
    header = raw[:16] + struct.pack('<4I', size + len(descriptor), flags, version, count + 1)
    return header + raw[32:pixels] + descriptor + raw[pixels:] + packed


def add_backing_tile(archives, image):
    raw, _ = archives.img(image)
    tile = archives.image(image, 4)
    if tile.size != (12, 13):
        raise ValueError('The navigation menu center tile has an unexpected size.')
    tile.putalpha(255)
    return append_sprite_frame(raw, tile, BACKING_FRAME)


def add_minimap_heading(archives, image):
    raw, frames = archives.img(image)
    frame = frames[2]
    if (frame.get('w'), frame.get('h'), frame.get('x'), frame.get('y')) != (202, 118, 0, 0):
        raise ValueError('The minimap banner and circular border have an unexpected layout.')
    # Keep the source title art in frame 2 for the round map and reuse its
    # top strip as a standalone frame when the expanded map covers the circle.
    heading = archives.image(image, 2).crop((0, 0, 202, 26))
    return append_sprite_frame(raw, heading, MINIMAP_HEADING_FRAME)


def extend_lorien_floor(archives, image):
    raw, frames = archives.img(image)
    if len(frames) != 1 or struct.unpack_from('<I', raw, 24)[0] != 2:
        raise ValueError(f'Unexpected Lorien tile layout: {image}')
    frame = frames[0]
    if ((frame.get('fmt'), frame.get('comp'), frame.get('w'), frame.get('mh'), frame.get('offset'))
            != (14, 6, 224, 480, 68)
            or frame['h'] < LORIEN_FLOOR_ROWS or frame['y'] + frame['h'] != frame['mh']):
        raise ValueError(f'Unexpected Lorien tile dimensions: {image}')

    stride = 2 * frame['w']
    pixels = zlib.decompress(raw[frame['offset']:frame['offset'] + frame['length']])
    if len(pixels) != stride * frame['h']:
        raise ValueError(f'Unexpected Lorien tile data: {image}')
    # Lorien draws these tiles 35 pixels above the canvas origin. Reflect the
    # ground below its last row and keep the logical tile and walkable region intact.
    extension = b''.join(pixels[len(pixels) - (row + 1) * stride:len(pixels) - row * stride]
                         for row in range(LORIEN_FLOOR_ROWS))
    packed = zlib.compress(pixels + extension)
    descriptor = struct.pack(
        '<9i', frame['fmt'], frame['comp'], frame['w'], frame['h'] + LORIEN_FLOOR_ROWS,
        len(packed), frame['x'], frame['y'], frame['mw'], frame['mh'])
    return raw[:32] + descriptor + packed


def read_patch(root, ref):
    data = (root / ref['patch']).read_bytes()
    if digest(data) != ref['patchSha256']:
        raise ValueError(f"UI patch failed verification: {ref['patch']}")
    return ref, data


def rebuild(base, patches):
    archive = base
    for ref, data in sorted(patches, key=lambda pair: pair[0]['offset'], reverse=True):
        archive = replace_image(archive, ref, data)
    return archive


def update_shared_sprites(root, spec, replacements):
    base_path = root / spec['base']
    base = base_path.read_bytes()
    if digest(base) != spec['baseSha256']:
        raise ValueError(f'The sprite base archive failed verification: {base_path.name}')

    archives = Npk(base_path.parent, all_archives=True)
    count, = struct.unpack_from('<I', base, 16)
    known_images = {item['image']: item for item in spec['images']}
    entries, updates = [], {}
    for image, filename, render, frames in replacements:
        source, offset, size = archives.entries[image]
        if source != base_path:
            raise ValueError(f'Unexpected archive for {image}.')
        index, = (i for i in range(count)
                  if struct.unpack_from('<II', base, 20 + i * 264) == (offset, size))
        entry = {'image': image, 'entryIndex': index, 'offset': offset, 'size': size}
        payload = render(archives, image)
        ref = {**entry, 'patch': 'localization/sprites/' + filename, 'patchSha256': digest(payload),
               'changedFrames': frames}
        if image in known_images:
            previous = [patch for variant in spec['languages'].values()
                        for patch in variant['patches'] if patch['image'] == image]
            if (known_images[image] != entry or 'zh-Hans' not in spec['languages']
                    or len(previous) != len(spec['languages'])):
                raise ValueError(f'The installed sprite patch differs from this build: {image}')
            if all(patch == ref for patch in previous):
                read_patch(root, ref)
                continue
            if image != BUTTONS or any(patch['patch'] != PREVIOUS_BUTTON_PATCH for patch in previous):
                raise ValueError(f'The installed sprite patch differs from this build: {image}')
        else:
            entries.append(entry)
        updates[image] = (ref, payload)
    if not updates:
        return False

    spec['languages'].setdefault('zh-Hans', {'patches': [], 'clientSha256': spec['baseSha256']})
    for language, variant in spec['languages'].items():
        patches = [read_patch(root, item) for item in variant['patches']]
        previous = rebuild(base, patches)
        if digest(previous) != variant['clientSha256']:
            raise ValueError(f'Could not rebuild {base_path.name} for {language}.')
        # Reapply the shared images at their original offsets with the other patches.
        patches = [(ref, payload) for ref, payload in patches if ref['image'] not in updates]
        patches.extend(updates.values())
        archive = rebuild(base, patches)
        accepted = set(variant.get('acceptedPreviousHashes', ()))
        accepted.add(variant['clientSha256'])
        variant['clientSha256'] = digest(archive)
        variant['acceptedPreviousHashes'] = sorted(accepted - {variant['clientSha256']})
        variant['patches'] = [ref for ref, _ in patches]
    spec['images'].extend(entries)
    spec['unchangedEntriesVerified'] = count - len(spec['images'])
    for ref, data in updates.values():
        patch_path = root / ref['patch']
        temporary = patch_path.with_suffix('.next')
        temporary.write_bytes(data)
        temporary.replace(patch_path)
    return True


def prepare(root):
    path = root / SPRITE_MANIFEST
    spec = json.loads(path.read_text(encoding='utf-8-sig'))
    map_spec = next((entry for entry in spec['additionalArchives']
                     if Path(entry['client']).name.lower() == 'sprite_map.npk'), None)
    if map_spec is None:
        raise ValueError('Missing Lorien map archive definition.')

    hud_changed = update_shared_sprites(root, spec, (
        (BUTTONS, 'hud-button-centering.img', center_navigation_buttons, list(range(BUTTON_FRAMES))),
        (WINDOW, 'hud-menu-backing.img', add_backing_tile, [BACKING_FRAME]),
        (MINIMAP, 'minimap-heading.img', add_minimap_heading, [MINIMAP_HEADING_FRAME]),
    ))
    floor_changed = update_shared_sprites(root, map_spec, (
        (f'sprite/map/01tile0{i}.img', f'lorien-floor-{i}.img', extend_lorien_floor, [0])
        for i in range(4)
    ))
    if hud_changed or floor_changed:
        write_spec(path, spec)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path, help='Staged portable game directory')
    prepare(parser.parse_args().root.resolve())
