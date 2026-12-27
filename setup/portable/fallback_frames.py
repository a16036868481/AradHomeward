"""Original procedural ACT12 fallback sprites. No external files, fonts or RNG.

Coordinates are in the clip's own canvas. Draw into a bounded sparse buffer,
then encode only the visible rectangle in the game's BGRA frame layout.
"""
from math import sin, cos, tau, ceil
from zlib import compress, crc32

INK = (17, 19, 32)
GOLD = (246, 185, 88)
IVORY = (255, 247, 202)
FROST = (107, 216, 252)
VIOLET = (174, 130, 238)
EMBER = (242, 91, 56)


class Canvas:
    def __init__(self, width, height):
        self.w, self.h = width, height
        self.pixels = {}

    def span(self, x1, x2, y, color, alpha):
        if not 0 <= y < self.h or alpha < 1:
            return
        pixel = bytes((*color[::-1], min(255, int(alpha))))
        for x in range(max(0, int(x1)), min(self.w, int(x2) + 1)):
            self.pixels[x, y] = pixel

    def box(self, x, y, w, h, color, alpha=255):
        for j in range(int(y), int(y + h)):
            self.span(x, x + w - 1, j, color, alpha)

    def polygon(self, points, color, alpha=255):
        edges = list(zip(points, points[1:] + points[:1]))
        for y in range(max(0, int(min(v for _, v in points))),
                       min(self.h, ceil(max(v for _, v in points)))):
            hits = sorted(x + (y-v)*(u-x)/(w-v) for (x, v), (u, w) in edges if min(v,w) <= y < max(v,w))
            for a, b in zip(hits[::2], hits[1::2]):
                self.span(ceil(a), b, y, color, alpha)

    def gem(self, x, y, a, b, color, alpha=255):
        self.polygon([(x-a,y), (x,y-b), (x+a,y), (x,y+b)], color, alpha)

    def disk(self, x, y, rx, ry, color, alpha=255):
        for d in range(-ry, ry + 1):
            extent = int(rx * (max(0, 1 - (d/ry)**2)**0.5))
            self.span(x-extent, x+extent, y+d, color, alpha)

    def frame(self):
        if not self.pixels:
            raise ValueError('Nothing painted')
        xs, ys = zip(*self.pixels)
        x, y = min(xs), min(ys)
        w, h = max(xs) - x + 1, max(ys) - y + 1
        raw = bytearray(w*h*4)
        for (i, j), pixel in self.pixels.items():
            k = 4*((j-y)*w+i-x)
            raw[k:k+4] = pixel
        return dict(fmt=16, comp=6, w=w, h=h, x=x, y=y, mw=self.w, mh=self.h), compress(raw, 7)


def palette(name):
    if any(word in name for word in ('dark', 'poison', 'curse', 'mosqueen', 'wraith')):
        return VIOLET
    if any(word in name for word in ('fire', 'blast', 'bomb', 'explosion', 'warning', 'danger')):
        return EMBER
    if any(word in name for word in ('ice', 'snow', 'wind', 'purewhite', 'shield', 'frost')):
        return FROST
    return GOLD


def badge(key, i):
    # A package glyph rather than a misleading image of a different costume.
    preview = key.startswith('interface/cashshop/')
    c = Canvas(73, 169) if preview else Canvas(28, 28)
    x, y = c.w//2, c.h//2
    accent = (GOLD, EMBER, FROST, VIOLET, (116, 226, 173))[(crc32(key.encode()) + i) % 5]
    if preview:
        c.gem(x, y, 32, 64, INK, 125)
        c.gem(x, y, 28, 56, accent, 75)
        c.gem(x, y, 26, 52, INK, 200)
        for j in (-1, 1):
            c.gem(x, y + j*39, 3, 6, IVORY)
            c.gem(x + j*16, y - j*12, 2, 4, accent)
    c.box(x-11, y-7, 22, 18, INK)
    c.box(x-9, y-4, 18, 13, accent)
    c.box(x-9, y-4, 18, 4, (82, 49, 70))
    c.box(x-12, y-7, 24, 5, accent)
    c.box(x-11, y-7, 22, 1, IVORY)
    c.box(x-2, y-7, 4, 16, IVORY)
    for j in (-1, 1):
        c.gem(x + j*4, y-9, 5, 4, accent)
        c.gem(x + j*5, y-9, 2, 2, INK)
    c.gem(x, y-7, 3, 3, IVORY)
    return c.frame()


def body(c, x, foot, radius, phase, accent, seed):
    # Floating sentry for legacy actors that have no surviving body layer.
    r = max(6, min(43, radius//2))
    y = int(foot - r*1.35 + 2*sin(phase))
    c.disk(x, foot, r, max(2, r//5), INK, 86)
    for side in (-1, 1):
        dx = x + side*(r + 2 + int(2*cos(phase)))
        c.gem(dx, y+4, r//3+2, r, INK)
        c.gem(dx, y+3, r//3, r-3, accent)
        c.gem(dx, y+2, r//5, r//2, IVORY)
        if seed & 1:
            c.gem(x+side*r//2, y-r+2, 3, 8, GOLD)
    c.gem(x, y, r+2, r+2, INK)
    c.gem(x, y, r, r, (63, 71, 94))
    c.polygon([(x-r,y),(x,y-r),(x+r,y),(x,y-r//2)], (180, 196, 210))
    c.gem(x, y, r*3//4, r//2, INK)
    c.gem(x, y, r//2, max(2, r//3), accent)
    c.gem(x, y, 2, max(2, r//4), IVORY)
    c.gem(x, y+r, 2, 5, accent)


def prop(c, x, foot, r, name, seed):
    h = min(foot, int(1.28*r))
    w = min(x, r)
    y = foot-h
    c.disk(x, foot-1, w, max(1, h//7), INK, 108)
    metal = any(s in name for s in ('tank', 'steel', 'machine', 'barrel', 'rifle', 'alarm', 'radio'))
    shade, base, edge = (((39, 44, 56), (83, 101, 115), (166, 185, 185)) if metal else
                         ((54, 35, 39), (122, 77, 47), (201, 147, 90)))
    if 'tower' in name or 'lantern' in name or 'alarm' in name:
        y = max(1, foot - min(foot, 3*r))
        c.box(x-5, y, 10, foot-y, INK)
        c.box(x-3, y, 4, foot-y, base)
        c.box(x-w//2, y+3, w, h//2, shade)
        c.box(x-w//3, y+6, 2*w//3, h//3, GOLD)
        c.gem(x, y+6+h//6, 3, max(2, h//7), IVORY)
        c.polygon([(x-w, y+5),(x,y-h//3),(x+w,y+5)], edge)
        c.box(x-w, y+5, w*2, 3, INK)
        return
    c.box(x-w, y, w*2, h, INK)
    c.box(x-w+2, y+2, w*2-4, h-4, base)
    c.box(x-w+3, y+2, w*2-6, 2, edge)
    for j in range(y+7, foot-2, 8):
        c.box(x-w+2, j, w*2-4, 2, shade)
    for j in (x-3*w//4, x+3*w//4):
        c.box(j-2, y, 5, h, shade)
        c.box(j-1, y+2, 1, h-4, edge)
        c.box(j-1, y+h//2, 2, 2, IVORY)
    if 'medicine' in name:
        c.box(x-2, y+h//2-6, 4, 12, EMBER)
        c.box(x-6, y+h//2-2, 12, 4, EMBER)
    elif 'barri' in name or seed % 3 == 0:
        c.polygon([(x-w+2,foot-6),(x-w+2,foot-2),(x+w-2,y+7),(x+w-2,y+3)], edge)


def effect(c, x, y, r, key, phase, t, accent, seed):
    opacity = int(65 + 180*sin(t*3.14159))
    if any(word in key for word in ('dust', 'destroy', '_p.', 'ptl', 'smoke', 'part', 'leaf', '나뭇잎', 'stone', 'debris')):
        for j in range(5):
            angle = seed + j*tau/5
            u = x+int(r*(.13+.69*t)*cos(angle))
            v = y+int(r*(.36*t*sin(angle)-.36*sin(t*3.14)))
            size = max(1, int(r*(.04+.07*(1-t))))
            if 'dust' in key or 'smoke' in key:
                c.disk(u, v, 2*size, size, (199, 181, 152), opacity//2)
            else:
                tint = (145, 190, 94) if 'leaf' in key or '나뭇잎' in key else accent
                c.gem(u, v, size+1, 2*size, tint, opacity)
                c.gem(u, v, 1, size, IVORY, opacity)
        c.gem(x, y, 1, 2, IVORY, opacity)
        return
    cut = any(word in key for word in ('strike', 'blade', 'attack', 'cut', 'scrach', 'hook', 'dagger'))
    if 'wall' in key or 'shield' in key:
        c.gem(x, y, r//2, r, accent, 72)
        c.gem(x, y, r//3, r-4, IVORY, 48)
    for arc in range(2):
        start = phase + arc*3.14
        sweep = 2.05 if cut else 2.83
        height = .94 if cut else .56
        for thickness, color, alpha in ((.19, accent, opacity//3), (.085, accent, opacity), (.028, IVORY, opacity)):
            points = []
            for edge in (1, -1):
                for s in (range(25) if edge == 1 else range(24,-1,-1)):
                    a = start + sweep*s/24
                    distance = r*(.63 + .22*t + edge*thickness*sin(s*3.14/24))
                    points.append((x+int(distance*cos(a)), y+int(height*distance*sin(a))))
            c.polygon(points, color, alpha)
    for j in range(5):
        a = phase+j*1.256+seed
        u, v = x+int(r*.7*cos(a)), y+int(r*.62*sin(a))
        c.gem(u, v, 1 + r//30, 2 + r//15, accent, opacity)
        c.gem(u, v, 1, 2 + r//25, IVORY, opacity)
    c.gem(x, y, 2, 4, IVORY, opacity)


def draw(key, anchor, index, count):
    if key.startswith(('interface/cashshop/', 'item/avatar/', 'item/stackable/')):
        return badge(key, index)
    seed = crc32(key.encode()) % 97
    ax, ay = anchor
    x = max(3, min(320, -ax or 18))
    foot = max(4, min(480, -ay or 24))
    radius = max(2, min(x-1, foot-1, 140))
    c = Canvas(2*x+1, foot+radius+1)
    phase = index*tau/count
    t = (index+.5)/count
    accent = palette(key)
    part = key.rsplit('/', 1)[-1].split('.')[0]
    if key.startswith('monster/') and part in {
        'mosqueen', 'mechanicgiselle', 'doctorgiselle', 'silverman', 'silverclown', 'silverclown_fluent',
        'silverclown_robert', 'silverclown_ballacrobat', 'silverclown_jugglingacrobat', 'silver_smallmana',
        'silver_smallmanb', 'silver_smallmanc', 'gusto', 'fatso', 'transfatso', 'crazyman', 'tripo', 'zx_5', 'zx_9',
        'zx_99_sub_one', 'zx_777'}:
        body(c, x, foot, radius, phase, accent, seed)
    elif key.startswith('map/') and count == 1 and not any(w in key for w in ('light', 'spider', 'leaf')):
        prop(c, x, foot, min(radius, 60), key, seed)
    else:
        center = max(radius, foot-radius//2) if foot > 60 else foot
        effect(c, x, center, radius, key, phase, t, accent, seed)
    return c.frame()
