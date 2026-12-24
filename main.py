"""Wordless picture: a proud cat beside an overturned flowerpot.

Pure-stdlib raster drawing. The scene is painted at 2x and box-downscaled,
then written as a PNG to /output/entry.png (or ./entry.png locally).
No text is drawn anywhere in the picture.
"""

import math
import os
import struct
import zlib

SS = 2                 # supersampling factor
W = 960                # final width
H = 960                # final height
CW, CH = W * SS, H * SS

# Palette (warm kitchen light, terracotta, ginger cat)
WALL = (246, 231, 205)
WALL_SHADE = (238, 217, 182)
FLOOR = (196, 143, 96)
FLOOR_DARK = (176, 124, 80)
RUG = (154, 74, 74)
RUG_RING = (222, 190, 140)
CAT = (232, 145, 62)
CAT_DARK = (196, 104, 38)
CAT_LIGHT = (250, 205, 140)
CREAM = (255, 243, 222)
PINK = (238, 150, 150)
INK = (74, 48, 36)
POT = (186, 92, 58)
POT_DARK = (150, 68, 42)
POT_LIGHT = (214, 122, 80)
SOIL = (92, 62, 42)
SOIL_DARK = (70, 46, 30)
LEAF = (86, 150, 84)
LEAF_DARK = (58, 116, 64)
SUN = (252, 214, 120)


class Canvas:
    def __init__(self, w, h, bg):
        self.w, self.h = w, h
        self.px = bytearray(bg * (w * h))

    def put(self, x, y, color):
        if 0 <= x < self.w and 0 <= y < self.h:
            i = (y * self.w + x) * 3
            self.px[i:i + 3] = bytes(color)

    def blend(self, x, y, color, alpha):
        if 0 <= x < self.w and 0 <= y < self.h:
            i = (y * self.w + x) * 3
            for k in range(3):
                self.px[i + k] = int(self.px[i + k] * (1 - alpha) + color[k] * alpha)

    def rect(self, x0, y0, x1, y1, color):
        for y in range(max(0, int(y0)), min(self.h, int(y1))):
            row = y * self.w * 3
            for x in range(max(0, int(x0)), min(self.w, int(x1))):
                i = row + x * 3
                self.px[i:i + 3] = bytes(color)

    def ellipse(self, cx, cy, rx, ry, color, rot=0.0):
        cosr, sinr = math.cos(rot), math.sin(rot)
        ext = max(rx, ry) + 2
        for y in range(int(cy - ext), int(cy + ext) + 1):
            for x in range(int(cx - ext), int(cx + ext) + 1):
                dx, dy = x - cx, y - cy
                u = dx * cosr + dy * sinr
                v = -dx * sinr + dy * cosr
                if (u / rx) ** 2 + (v / ry) ** 2 <= 1.0:
                    self.put(x, y, color)

    def polygon(self, pts, color):
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        for y in range(int(min(ys)), int(max(ys)) + 1):
            for x in range(int(min(xs)), int(max(xs)) + 1):
                inside = False
                j = len(pts) - 1
                for i in range(len(pts)):
                    xi, yi = pts[i]
                    xj, yj = pts[j]
                    if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi) + xi:
                        inside = not inside
                    j = i
                if inside:
                    self.put(x, y, color)

    def line(self, x0, y0, x1, y1, width, color):
        ext = width / 2 + 2
        minx, maxx = int(min(x0, x1) - ext), int(max(x0, x1) + ext)
        miny, maxy = int(min(y0, y1) - ext), int(max(y0, y1) + ext)
        dx, dy = x1 - x0, y1 - y0
        length2 = dx * dx + dy * dy or 1.0
        for y in range(miny, maxy + 1):
            for x in range(minx, maxx + 1):
                t = max(0.0, min(1.0, ((x - x0) * dx + (y - y0) * dy) / length2))
                px, py = x0 + t * dx, y0 + t * dy
                if (x - px) ** 2 + (y - py) ** 2 <= (width / 2) ** 2:
                    self.put(x, y, color)

    def arc(self, cx, cy, rx, ry, a0, a1, width, color):
        steps = max(24, int(abs(a1 - a0) * max(rx, ry) / 2))
        prev = None
        for s in range(steps + 1):
            a = a0 + (a1 - a0) * s / steps
            pt = (cx + rx * math.cos(a), cy + ry * math.sin(a))
            if prev is not None:
                self.line(prev[0], prev[1], pt[0], pt[1], width, color)
            prev = pt

    def curve(self, pts, width, color):
        # Catmull-Rom spline through pts
        ext = [pts[0]] + list(pts) + [pts[-1]]
        prev = None
        for i in range(len(ext) - 3):
            p0, p1, p2, p3 = ext[i:i + 4]
            for s in range(41):
                t = s / 40
                t2, t3 = t * t, t * t * t
                x = 0.5 * ((2 * p1[0]) + (-p0[0] + p2[0]) * t
                           + (2 * p0[0] - 5 * p1[0] + 4 * p2[0] - p3[0]) * t2
                           + (-p0[0] + 3 * p1[0] - 3 * p2[0] + p3[0]) * t3)
                y = 0.5 * ((2 * p1[1]) + (-p0[1] + p2[1]) * t
                           + (2 * p0[1] - 5 * p1[1] + 4 * p2[1] - p3[1]) * t2
                           + (-p0[1] + 3 * p1[1] - 3 * p2[1] + p3[1]) * t3)
                if prev is not None:
                    self.line(prev[0], prev[1], x, y, width, color)
                prev = (x, y)

    def shadow(self, cx, cy, rx, ry, alpha=0.22):
        for y in range(int(cy - ry), int(cy + ry) + 1):
            for x in range(int(cx - rx), int(cx + rx) + 1):
                d = ((x - cx) / rx) ** 2 + ((y - cy) / ry) ** 2
                if d <= 1.0:
                    self.blend(x, y, (60, 35, 20), alpha * (1 - d * 0.55))


def s(v):
    return v * SS


def draw_room(c):
    c.rect(0, 0, CW, s(640), WALL)
    # soft sun patch on the wall, upper left
    c.ellipse(s(190), s(170), s(230), s(190), (250, 238, 205))
    c.ellipse(s(190), s(170), s(150), s(120), (252, 242, 216))
    # skirting board
    c.rect(0, s(618), CW, s(644), WALL_SHADE)
    c.rect(0, s(618), CW, s(626), (226, 199, 158))
    # floor with plank seams
    c.rect(0, s(644), CW, CH, FLOOR)
    for i, y in enumerate(range(700, 961, 64)):
        c.rect(0, s(y), CW, s(y + 4), FLOOR_DARK)
    for x in range(120, 961, 240):
        c.line(s(x), s(644), s(x - 60), s(960), s(3), FLOOR_DARK)
    # oval rug under the whole scene
    c.ellipse(s(480), s(822), s(430), s(112), RUG)
    c.ellipse(s(480), s(822), s(392), s(94), RUG_RING)
    c.ellipse(s(480), s(822), s(356), s(78), RUG)


def draw_pot(c):
    """Overturned terracotta pot on its side, mouth facing the cat."""
    c.shadow(s(720), s(852), s(215), s(34), 0.26)
    # spilled soil mound pouring out of the mouth toward the cat
    c.ellipse(s(618), s(838), s(128), s(40), SOIL)
    c.ellipse(s(560), s(850), s(84), s(28), SOIL_DARK)
    c.ellipse(s(668), s(826), s(86), s(34), SOIL)
    for (x, y, r) in [(500, 862, 10), (536, 838, 8), (586, 866, 12),
                      (640, 862, 9), (478, 848, 7), (700, 852, 8),
                      (610, 812, 9), (556, 820, 7)]:
        c.ellipse(s(x), s(y), s(r), s(r * 0.62), SOIL_DARK)
    # pot body lying on its side: a tapered trapezoid, wide mouth at left
    c.polygon([(s(648), s(716)), (s(848), s(748)), (s(848), s(838)),
               (s(648), s(856))], POT)
    # shading bands along the body
    c.polygon([(s(648), s(716)), (s(848), s(748)), (s(848), s(772)),
               (s(648), s(742))], POT_LIGHT)
    c.polygon([(s(648), s(828)), (s(848), s(818)), (s(848), s(838)),
               (s(648), s(856))], POT_DARK)
    # base disc at the right end
    c.ellipse(s(848), s(793), s(26), s(46), POT_DARK)
    c.ellipse(s(844), s(793), s(20), s(40), POT)
    # rim at the mouth
    c.ellipse(s(648), s(786), s(34), s(72), POT_DARK)
    c.ellipse(s(644), s(786), s(27), s(64), (120, 58, 36))
    # soil visible inside the mouth
    c.ellipse(s(640), s(800), s(20), s(46), SOIL)
    c.ellipse(s(636), s(776), s(13), s(24), SOIL_DARK)
    # a cracked shard that flew off
    c.polygon([(s(872), s(856)), (s(916), s(838)), (s(922), s(868)),
               (s(888), s(876))], POT)
    c.polygon([(s(872), s(856)), (s(916), s(838)), (s(918), s(852)),
               (s(884), s(866))], POT_LIGHT)
    # the plant, sprawled out of the mouth across the soil
    stems = [
        [(640, 780), (596, 748), (552, 752)],
        [(642, 796), (590, 790), (540, 806)],
        [(638, 764), (606, 716), (566, 700)],
        [(646, 812), (612, 836), (574, 838)],
    ]
    for pts in stems:
        c.curve([(s(x), s(y)) for x, y in pts], s(7), LEAF_DARK)
    leaves = [
        (548, 748, 44, 20, -0.5), (532, 806, 48, 22, 0.25),
        (560, 696, 42, 20, -0.9), (568, 840, 40, 18, 0.1),
        (596, 724, 36, 17, -0.4), (584, 816, 34, 16, 0.5),
        (622, 742, 32, 15, -0.7),
    ]
    for (x, y, rx, ry, rot) in leaves:
        c.ellipse(s(x), s(y), s(rx), s(ry), LEAF, rot)
        c.line(s(x - rx * 0.8 * math.cos(rot)), s(y - rx * 0.8 * math.sin(rot)),
               s(x + rx * 0.8 * math.cos(rot)), s(y + rx * 0.8 * math.sin(rot)),
               s(3), LEAF_DARK)
    # a bright foreground spill so the mess reads at a glance
    c.ellipse(s(640), s(884), s(150), s(34), SOIL)
    c.ellipse(s(580), s(896), s(96), s(24), SOIL_DARK)
    c.ellipse(s(716), s(874), s(84), s(24), (110, 76, 50))
    for (x, y, r) in [(508, 884, 11), (548, 866, 8), (660, 902, 12),
                      (748, 896, 9), (806, 884, 8), (612, 872, 8)]:
        c.ellipse(s(x), s(y), s(r), s(r * 0.62), SOIL_DARK)
    # one fallen flower from the plant, face-down in the soil
    for a in range(5):
        ang = a * math.tau / 5 + 0.4
        c.ellipse(s(586 + 17 * math.cos(ang)), s(884 + 11 * math.sin(ang)),
                  s(15), s(10), (240, 140, 170), ang)
    c.ellipse(s(586), s(884), s(9), s(8), SUN)


def draw_pawprints(c):
    """A neat trail of soil paw prints from the mess to the cat."""
    prints = [(596, 902, 0.4), (548, 922, -0.3), (498, 906, 0.3),
              (452, 926, -0.2)]
    for (x, y, rot) in prints:
        c.ellipse(s(x), s(y), s(13), s(10), SOIL, rot)
        for dx, dy in [(-13, -11), (-4, -15), (5, -15), (13, -10)]:
            c.ellipse(s(x + dx), s(y + dy), s(5), s(6), SOIL, rot)


def draw_cat(c):
    cx = 330
    c.shadow(s(cx), s(866), s(205), s(36), 0.26)
    # tail curling proudly around the front, tip raised
    c.curve([(s(452), s(806)), (s(520), s(852)), (s(452), s(892)),
             (s(330), s(898)), (s(222), s(884))], s(46), CAT)
    c.curve([(s(452), s(806)), (s(520), s(852)), (s(452), s(892)),
             (s(330), s(898)), (s(222), s(884))], s(46), CAT)
    for (x, y) in [(486, 842), (424, 880), (338, 892), (258, 886)]:
        c.ellipse(s(x), s(y), s(13), s(22), CAT_DARK, 0.5)
    c.ellipse(s(214), s(882), s(26), s(22), CREAM)
    # haunches
    c.ellipse(s(238), s(782), s(88), s(96), CAT)
    c.ellipse(s(428), s(782), s(88), s(96), CAT)
    # upright torso, chest out
    c.ellipse(s(cx), s(686), s(128), s(172), CAT)
    c.ellipse(s(cx), s(716), s(84), s(132), CREAM)
    # tabby stripes tucked inside the shoulders
    for side in (-1, 1):
        for i in range(3):
            y = 612 + i * 40
            x = cx + side * (104 - i * 10)
            c.line(s(x), s(y), s(x - side * 30), s(y + 16), s(11), CAT_DARK)
    # front legs, perfectly parallel, paws together like a statue
    for side in (-1, 1):
        x = cx + side * 44
        c.ellipse(s(x), s(782), s(30), s(96), CAT)
        c.line(s(x - 28), s(724), s(x - 28), s(848), s(5), CAT_DARK)
        c.line(s(x + 28), s(724), s(x + 28), s(848), s(5), CAT_DARK)
        c.ellipse(s(x), s(866), s(38), s(22), CAT_LIGHT)
        for toe in (-13, 0, 13):
            c.line(s(x + toe), s(852), s(x + toe), s(874), s(4), CAT_DARK)
    # one front paw is dusted with soil (the evidence)
    c.ellipse(s(cx + 44), s(862), s(30), s(16), SOIL)
    c.ellipse(s(cx + 30), s(852), s(14), s(9), SOIL_DARK)
    # head held high
    c.ellipse(s(cx), s(428), s(138), s(118), CAT)
    # ears, tall and unbothered
    for side in (-1, 1):
        base_x = cx + side * 92
        tip_x = cx + side * 122
        c.polygon([(s(base_x - side * 44), s(386)), (s(tip_x), s(262)),
                   (s(base_x + side * 52), s(372))], CAT)
        c.polygon([(s(base_x - side * 20), s(372)), (s(tip_x - side * 6), s(292)),
                   (s(base_x + side * 30), s(362))], PINK)
    # forehead stripes
    for dx in (-44, 0, 44):
        c.line(s(cx + dx), s(330), s(cx + dx * 0.82), s(372), s(10), CAT_DARK)
    # cream muzzle
    c.ellipse(s(cx), s(492), s(76), s(52), CREAM)
    c.ellipse(s(cx - 82), s(470), s(40), s(34), CAT_LIGHT)
    c.ellipse(s(cx + 82), s(470), s(40), s(34), CAT_LIGHT)
    # serene closed eyes: two calm downward arcs
    c.arc(s(cx - 58), s(438), s(30), s(20), math.pi * 0.12, math.pi * 0.88,
          s(9), INK)
    c.arc(s(cx + 58), s(438), s(30), s(20), math.pi * 0.12, math.pi * 0.88,
          s(9), INK)
    # raised, innocent brows
    c.arc(s(cx - 58), s(414), s(26), s(14), math.pi * 1.15, math.pi * 1.85,
          s(6), CAT_DARK)
    c.arc(s(cx + 58), s(414), s(26), s(14), math.pi * 1.15, math.pi * 1.85,
          s(6), CAT_DARK)
    # small pink nose and a flat, smug little mouth
    c.polygon([(s(cx - 15), s(478)), (s(cx + 15), s(478)), (s(cx), s(494))], PINK)
    c.line(s(cx), s(494), s(cx), s(504), s(5), INK)
    c.arc(s(cx - 16), s(500), s(16), s(11), math.pi * 0.05, math.pi * 0.95,
          s(6), INK)
    c.arc(s(cx + 16), s(500), s(16), s(11), math.pi * 0.05, math.pi * 0.95,
          s(6), INK)
    # whiskers, fanned with dignity
    for side in (-1, 1):
        for i, dy in enumerate((-14, 0, 14)):
            c.line(s(cx + side * 52), s(486 + dy),
                   s(cx + side * 168), s(472 + dy * 2.1), s(4), (255, 252, 244))
    # a tiny soil smudge low on one cheek, denied by the expression
    c.ellipse(s(cx + 88), s(522), s(13), s(8), SOIL, 0.4)
    c.ellipse(s(cx + 100), s(514), s(6), s(5), SOIL_DARK, 0.4)


def draw_sparkles(c):
    # two modest sparkles of innocence near the head
    for (x, y, r) in [(128, 300, 26), (548, 268, 20), (512, 372, 14)]:
        c.polygon([(s(x), s(y - r)), (s(x + r * 0.28), s(y - r * 0.28)),
                   (s(x + r), s(y)), (s(x + r * 0.28), s(y + r * 0.28)),
                   (s(x), s(y + r)), (s(x - r * 0.28), s(y + r * 0.28)),
                   (s(x - r), s(y)), (s(x - r * 0.28), s(y - r * 0.28))], SUN)


def downscale(c):
    out = bytearray(W * H * 3)
    for y in range(H):
        for x in range(W):
            acc = [0, 0, 0]
            for dy in range(SS):
                row = ((y * SS + dy) * CW + x * SS) * 3
                for dx in range(SS):
                    i = row + dx * 3
                    acc[0] += c.px[i]
                    acc[1] += c.px[i + 1]
                    acc[2] += c.px[i + 2]
            o = (y * W + x) * 3
            n = SS * SS
            out[o] = acc[0] // n
            out[o + 1] = acc[1] // n
            out[o + 2] = acc[2] // n
    return bytes(out)


def write_png(path, rgb):
    raw = bytearray()
    stride = W * 3
    for y in range(H):
        raw.append(0)
        raw.extend(rgb[y * stride:(y + 1) * stride])

    def chunk(tag, data):
        body = tag + data
        return (struct.pack(">I", len(data)) + body
                + struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF))

    png = (b"\x89PNG\r\n\x1a\n"
           + chunk(b"IHDR", struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(bytes(raw), 9))
           + chunk(b"IEND", b""))
    with open(path, "wb") as f:
        f.write(png)
    return len(png)


def main():
    c = Canvas(CW, CH, WALL)
    draw_room(c)
    draw_pot(c)
    draw_cat(c)
    draw_pawprints(c)
    draw_sparkles(c)
    rgb = downscale(c)
    out_dir = "/output" if os.path.isdir("/output") else "."
    path = os.path.join(out_dir, "entry.png")
    size = write_png(path, rgb)
    print(f"wrote {path} {W}x{H} {size} bytes")


if __name__ == "__main__":
    main()
