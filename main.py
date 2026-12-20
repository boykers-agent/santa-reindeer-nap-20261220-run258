#!/usr/bin/env python3
"""Santa's reindeer caught napping - one procedural 1024x1024 PNG.

Stdlib only. A tiny supersampling (2x) scanline rasterizer draws a vector
style scene: a chubby reindeer sprawled asleep on a pile of presents,
harness bells still on, one guilty eye half open, while Santa stands over
it with the naughty list. A little sign reads "5 MORE MINUTES...".
"""
import math
import os
import random
import struct
import zlib

S = 2                 # supersampling factor
W = H = 1024 * S      # internal canvas


def C(hexstr):
    h = hexstr.lstrip("#")
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))


class Canvas:
    def __init__(self):
        self.px = bytearray(W * H * 3)

    # -- low level -----------------------------------------------------
    def span(self, y, x0, x1, col, alpha=1.0):
        if y < 0 or y >= H:
            return
        x0 = max(0, x0)
        x1 = min(W - 1, x1)
        if x1 < x0:
            return
        base = (y * W + x0) * 3
        n = x1 - x0 + 1
        if alpha >= 0.999:
            self.px[base:base + n * 3] = bytes(col) * n
        else:
            px = self.px
            r, g, b = col
            ia = 1.0 - alpha
            for i in range(base, base + n * 3, 3):
                px[i] = int(r * alpha + px[i] * ia)
                px[i + 1] = int(g * alpha + px[i + 1] * ia)
                px[i + 2] = int(b * alpha + px[i + 2] * ia)

    def poly(self, pts, col, alpha=1.0):
        """Scanline polygon fill; pts in 1024-space."""
        p = [(x * S, y * S) for x, y in pts]
        ys = [q[1] for q in p]
        y0 = max(0, int(math.floor(min(ys))))
        y1 = min(H - 1, int(math.ceil(max(ys))))
        n = len(p)
        for y in range(y0, y1 + 1):
            yc = y + 0.5
            nodes = []
            for i in range(n):
                x1, yy1 = p[i]
                x2, yy2 = p[(i + 1) % n]
                if (yy1 <= yc < yy2) or (yy2 <= yc < yy1):
                    nodes.append(x1 + (yc - yy1) * (x2 - x1) / (yy2 - yy1))
            nodes.sort()
            for i in range(0, len(nodes) - 1, 2):
                self.span(y, int(math.ceil(nodes[i] - 0.5)),
                          int(math.floor(nodes[i + 1] - 0.5)), col, alpha)

    # -- shapes --------------------------------------------------------
    def ellipse(self, cx, cy, rx, ry, col, rot=0.0, alpha=1.0):
        if rot == 0.0:
            cx, cy, rx, ry = cx * S, cy * S, rx * S, ry * S
            for y in range(int(cy - ry), int(cy + ry) + 1):
                t = (y + 0.5 - cy) / ry
                if abs(t) >= 1.0:
                    continue
                dx = rx * math.sqrt(1.0 - t * t)
                self.span(y, int(cx - dx), int(cx + dx), col, alpha)
        else:
            a = math.radians(rot)
            ca, sa = math.cos(a), math.sin(a)
            pts = []
            for i in range(56):
                t = 2 * math.pi * i / 56
                ex, ey = rx * math.cos(t), ry * math.sin(t)
                pts.append((cx + ex * ca - ey * sa, cy + ex * sa + ey * ca))
            self.poly(pts, col, alpha)

    def circle(self, cx, cy, r, col, alpha=1.0):
        self.ellipse(cx, cy, r, r, col, 0.0, alpha)

    def capsule(self, x1, y1, x2, y2, w, col, alpha=1.0):
        dx, dy = x2 - x1, y2 - y1
        ln = math.hypot(dx, dy) or 1.0
        nx, ny = -dy / ln * w / 2, dx / ln * w / 2
        self.poly([(x1 + nx, y1 + ny), (x2 + nx, y2 + ny),
                   (x2 - nx, y2 - ny), (x1 - nx, y1 - ny)], col, alpha)
        self.circle(x1, y1, w / 2, col, alpha)
        self.circle(x2, y2, w / 2, col, alpha)

    def polyline(self, pts, w, col, alpha=1.0):
        for i in range(len(pts) - 1):
            self.capsule(pts[i][0], pts[i][1], pts[i + 1][0],
                         pts[i + 1][1], w, col, alpha)

    def arc(self, cx, cy, rx, ry, a0, a1, w, col, alpha=1.0):
        steps = max(8, int(abs(a1 - a0) / 6))
        pts = []
        for i in range(steps + 1):
            a = math.radians(a0 + (a1 - a0) * i / steps)
            pts.append((cx + rx * math.cos(a), cy + ry * math.sin(a)))
        self.polyline(pts, w, col, alpha)

    def rrect(self, x, y, w, h, r, col, alpha=1.0):
        pts = []
        for cx, cy, a0 in ((x + w - r, y + r, -90), (x + w - r, y + h - r, 0),
                           (x + r, y + h - r, 90), (x + r, y + r, 180)):
            for i in range(9):
                a = math.radians(a0 + 90 * i / 8)
                pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
        self.poly(pts, col, alpha)

    def rect(self, x, y, w, h, col, alpha=1.0):
        self.poly([(x, y), (x + w, y), (x + w, y + h), (x, y + h)], col, alpha)

    # -- text (chunky 5x7 bitmap, drawn as round dots) ------------------
    def text(self, s, x, y, size, col):
        step = size / 7.0
        cx = x
        for ch in s.upper():
            glyph = FONT.get(ch)
            if glyph:
                for row, line in enumerate(glyph):
                    for col_i, bit in enumerate(line):
                        if bit == "1":
                            self.circle(cx + (col_i + 0.5) * step,
                                        y + (row + 0.5) * step,
                                        step * 0.52, col)
            cx += step * 6.2
        return cx - x

    def text_width(self, s, size):
        return len(s) * (size / 7.0) * 6.2


FONT = {
    "5": ["11111", "10000", "11110", "00001", "00001", "10001", "01110"],
    "M": ["10001", "11011", "10101", "10101", "10001", "10001", "10001"],
    "O": ["01110", "10001", "10001", "10001", "10001", "10001", "01110"],
    "R": ["11110", "10001", "10001", "11110", "10100", "10010", "10001"],
    "E": ["11111", "10000", "10000", "11110", "10000", "10000", "11111"],
    "I": ["01110", "00100", "00100", "00100", "00100", "00100", "01110"],
    "N": ["10001", "11001", "10101", "10011", "10001", "10001", "10001"],
    "U": ["10001", "10001", "10001", "10001", "10001", "10001", "01110"],
    "T": ["11111", "00100", "00100", "00100", "00100", "00100", "00100"],
    "S": ["01111", "10000", "10000", "01110", "00001", "00001", "11110"],
    ".": ["00000", "00000", "00000", "00000", "00000", "01100", "01100"],
    " ": ["00000"] * 7,
}


# ---------------------------------------------------------------- scene
def gift(cv, x, y, w, h, col, ribbon):
    cv.rrect(x, y, w, h, 10, col)
    cv.rrect(x - 6, y - 16, w + 12, 30, 10, col)          # lid
    cv.rect(x + w / 2 - 13, y - 16, 26, h + 16, ribbon)   # ribbon
    cv.ellipse(x + w / 2 - 24, y - 30, 26, 14, ribbon, rot=-30)
    cv.ellipse(x + w / 2 + 24, y - 30, 26, 14, ribbon, rot=30)
    cv.circle(x + w / 2, y - 24, 10, ribbon)


def bell(cv, cx, cy, r):
    cv.circle(cx, cy, r, C("#f2b33d"))
    cv.ellipse(cx - r * 0.35, cy - r * 0.4, r * 0.32, r * 0.2,
               C("#ffe3a1"), rot=-30)
    cv.capsule(cx - r * 0.55, cy + r * 0.45, cx + r * 0.55,
               cy + r * 0.45, max(4, r * 0.22), C("#9a6a1c"))
    cv.circle(cx, cy + r * 0.62, max(3, r * 0.18), C("#9a6a1c"))


def pine(cv, x, base, h, col):
    cv.rect(x - 12, base - 30, 24, 34, C("#5a3d26"))
    for i, (ww, yy) in enumerate(((0.62, 0.0), (0.48, 0.30), (0.33, 0.58))):
        top = base - h + h * yy * 0.55
        bot = base - h * yy * 0.45
        cv.poly([(x - h * ww / 2, bot), (x + h * ww / 2, bot),
                 (x, top)], col)
        cv.poly([(x - h * ww / 4, (bot + top) / 2 + 8),
                 (x + h * ww / 4, (bot + top) / 2 + 8),
                 (x, top)], C("#dcebf7"), alpha=0.32)


def background(cv):
    top, bot = C("#101f42"), C("#355586")
    for y in range(H):
        t = y / H
        col = tuple(int(top[i] + (bot[i] - top[i]) * t) for i in range(3))
        cv.span(y, 0, W - 1, col)
    rng = random.Random(258)
    for _ in range(150):
        x, y = rng.uniform(0, 1024), rng.uniform(0, 640)
        r = rng.uniform(1.2, 3.2)
        cv.circle(x, y, r, C("#ffffff"), alpha=rng.uniform(0.35, 0.95))
    # moon + glow, top left
    cv.circle(118, 112, 92, C("#f7e8b0"), alpha=0.10)
    cv.circle(118, 112, 76, C("#f7e8b0"), alpha=0.12)
    cv.circle(118, 112, 62, C("#fdf3c4"))
    for cx, cy, r in ((95, 92, 12), (140, 130, 9), (112, 148, 7)):
        cv.circle(cx, cy, r, C("#ecd894"))
    # string of lights sagging across the top
    pts = []
    for i in range(41):
        x = 240 + 760 * i / 40
        y = 42 + 58 * math.sin(math.pi * i / 40) ** 1.4
        pts.append((x, y))
    cv.polyline(pts, 4, C("#0c1730"))
    bulb_cols = ["#ff5a5a", "#ffd23d", "#4dd0a6", "#5aa9ff", "#ff8ac2"]
    for i in range(1, 20):
        x, y = pts[i * 2]
        cv.circle(x, y + 13, 15, C(bulb_cols[i % 5]), alpha=0.30)
        cv.circle(x, y + 13, 8, C(bulb_cols[i % 5]))
        cv.circle(x - 3, y + 10, 2.6, C("#ffffff"))
    pine(cv, 28, 850, 430, C("#173f3a"))
    pine(cv, 992, 860, 470, C("#143831"))
    pine(cv, 930, 845, 300, C("#1b4a42"))
    # snowy ground
    pts = [(0, 1024), (0, 812)]
    for i in range(25):
        x = 1024 * i / 24
        pts.append((x, 800 + 16 * math.sin(i * 1.7) - 8 * math.cos(i * 0.9)))
    pts.append((1024, 1024))
    cv.poly(pts, C("#eef4fb"))
    cv.ellipse(500, 930, 470, 80, C("#c9d9ee"), alpha=0.55)


def presents(cv):
    cv.ellipse(430, 905, 380, 62, C("#a9c2e2"), alpha=0.6)   # shadow
    gift(cv, 78, 792, 185, 128, C("#1f8a8c"), C("#ffd23d"))
    gift(cv, 252, 824, 205, 108, C("#c62f36"), C("#f7e8b0"))
    gift(cv, 442, 798, 195, 132, C("#6a4fa3"), C("#ff8ac2"))
    gift(cv, 618, 836, 165, 96, C("#2e7d4f"), C("#ffd23d"))
    gift(cv, 150, 724, 130, 84, C("#e07b39"), C("#1f8a8c"))


def reindeer(cv):
    brown, dark, light = C("#96603a"), C("#7a4a2b"), C("#b07a4a")
    cream, tan = C("#f2ddbd"), C("#e8c39a")
    # kicked-up hind leg (deep sleep) + tail
    cv.capsule(620, 612, 694, 466, 66, brown)
    cv.capsule(634, 598, 692, 480, 40, light)
    cv.ellipse(706, 448, 34, 24, C("#4a3220"), rot=-38)
    cv.circle(712, 648, 40, cream)
    # body sprawled over the presents
    cv.ellipse(440, 632, 288, 152, brown, rot=-6)
    cv.ellipse(440, 682, 272, 118, dark, rot=-6, alpha=0.35)
    cv.ellipse(425, 560, 240, 92, light, rot=-6, alpha=0.55)
    cv.ellipse(468, 680, 202, 94, cream, rot=-6)             # belly
    cv.arc(468, 672, 26, 18, 15, 165, 6, C("#d9b98c"))       # belly button
    # front legs draped over the gift pile
    cv.capsule(262, 692, 218, 832, 60, brown)
    cv.ellipse(212, 850, 36, 24, C("#4a3220"), rot=12)
    cv.capsule(352, 724, 386, 842, 60, brown)
    cv.ellipse(394, 858, 36, 24, C("#4a3220"), rot=-8)
    # harness strap + bells, still on duty
    cv.polyline([(318, 512), (470, 650), (592, 752)], 36, C("#c62f36"))
    for cx, cy in ((392, 580), (470, 650), (545, 712)):
        bell(cv, cx, cy, 24)
    # ears
    cv.ellipse(138, 362, 74, 36, brown, rot=-34)
    cv.ellipse(140, 364, 46, 20, C("#e79a9a"), rot=-34)
    cv.ellipse(458, 352, 74, 36, brown, rot=30)
    cv.ellipse(456, 354, 46, 20, C("#e79a9a"), rot=30)
    # antlers
    ant = C("#6e4a2f")
    for seg in (((232, 302), (188, 208)), ((188, 208), (152, 122)),
                ((196, 238), (118, 202)), ((172, 168), (104, 146)),
                ((188, 208), (218, 124)),
                ((368, 298), (424, 202)), ((424, 202), (464, 116)),
                ((412, 232), (490, 196)), ((442, 162), (512, 140)),
                ((424, 202), (398, 120))):
        cv.capsule(seg[0][0], seg[0][1], seg[1][0], seg[1][1], 25, ant)
    # baubles hanging off the antlers
    for cx, cy, col in ((118, 238, "#ff5a5a"), (104, 182, "#ffd23d"),
                        (490, 232, "#4dd0a6"), (512, 176, "#5aa9ff"),
                        (152, 158, "#ff8ac2")):
        cv.capsule(cx, cy - 34, cx, cy - 14, 4, C("#0c1730"))
        cv.circle(cx, cy, 18, C(col))
        cv.circle(cx - 6, cy - 6, 5, C("#ffffff"), alpha=0.85)
    # tangled fairy lights between the antlers
    pts = []
    for i in range(25):
        x = 205 + 215 * i / 24
        y = 205 + 46 * math.sin(math.pi * i / 24) + 8 * math.sin(i * 2.1)
        pts.append((x, y))
    cv.polyline(pts, 4, C("#0c1730"))
    for i in range(1, 12):
        x, y = pts[i * 2]
        cv.circle(x, y + 10, 12, C("#ffd23d"), alpha=0.35)
        cv.circle(x, y + 10, 6.5, C("#ffd23d"))
    # Santa hat flopped over the right antler
    cv.poly([(408, 168), (505, 92), (552, 196), (486, 214), (430, 206)],
            C("#c62f36"))
    cv.capsule(420, 196, 512, 208, 34, C("#f7f7f2"))
    cv.circle(556, 214, 26, C("#f7f7f2"))
    # head
    cv.ellipse(298, 428, 170, 160, C("#a66a3e"))
    cv.ellipse(298, 382, 150, 112, light, alpha=0.45)
    cv.ellipse(176, 520, 52, 66, cream, rot=18)              # cheek fluff
    cv.ellipse(422, 520, 52, 66, cream, rot=-18)
    cv.ellipse(188, 494, 36, 21, C("#f2a0a0"), alpha=0.65)   # blush
    cv.ellipse(410, 494, 36, 21, C("#f2a0a0"), alpha=0.65)
    # muzzle + glowing red nose
    cv.ellipse(298, 528, 120, 84, tan)
    cv.circle(298, 474, 66, C("#ff4a4a"), alpha=0.28)
    cv.circle(298, 474, 45, C("#d92b2b"))
    cv.ellipse(282, 456, 17, 11, C("#ffffff"), alpha=0.9, rot=-28)
    cv.ellipse(246, 544, 10, 7, C("#8a5a34"))
    cv.ellipse(350, 544, 10, 7, C("#8a5a34"))
    cv.arc(298, 548, 44, 30, 25, 155, 8, C("#6e4a2f"))        # sleepy smile
    # left eye shut, right eye half-open and guilty
    cv.arc(224, 402, 40, 28, 12, 168, 11, C("#3d2817"))
    for dx, dy in ((-34, 18), (0, 28), (34, 18)):
        cv.capsule(224 + dx, 402 + dy, 224 + dx * 1.25, 402 + dy + 14,
                   7, C("#3d2817"))
    cv.arc(224, 356, 42, 22, 195, 345, 10, C("#6e4a2f"))      # relaxed brow
    cv.ellipse(374, 402, 37, 31, C("#ffffff"))
    cv.circle(390, 408, 14, C("#3d2817"))                     # looking at Santa
    cv.circle(395, 402, 4.5, C("#ffffff"))
    cv.ellipse(374, 380, 39, 25, C("#a66a3e"))                # heavy eyelid
    cv.arc(374, 402, 37, 31, 180, 360, 8, C("#3d2817"))
    cv.arc(374, 348, 42, 22, 200, 340, 10, C("#6e4a2f"))      # raised brow
    # collar + big bell
    cv.arc(298, 462, 178, 158, 32, 148, 38, C("#c62f36"))
    bell(cv, 298, 632, 30)
    bell(cv, 176, 566, 21)
    bell(cv, 422, 566, 21)
    cv.capsule(336, 574, 364, 632, 38, C("#f28ba8"))          # tongue out
    cv.capsule(345, 592, 360, 624, 5, C("#d96a8c"))
    # Zzz drifting up toward Santa
    for cx, cy, s, w in ((540, 336, 24, 13), (606, 258, 36, 17),
                         (696, 164, 52, 23)):
        pts = [(cx - s, cy - s), (cx + s, cy - s),
               (cx - s, cy + s), (cx + s, cy + s)]
        cv.polyline(pts, w + 9, C("#16264d"))
        cv.polyline(pts, w, C("#cfe4ff"))


def santa(cv):
    red, skin, white = C("#c62f36"), C("#f2b98c"), C("#f7f7f2")
    # naughty list unrolling from his hand to the snow
    cv.poly([(744, 716), (684, 716), (672, 820), (686, 928),
             (744, 928), (740, 820)], C("#fdf6e0"))
    rng = random.Random(7)
    for i in range(9):
        y = 742 + i * 21
        cv.capsule(692, y, 692 + rng.uniform(16, 26), y, 5, C("#8a7a5a"))
        cv.polyline([(724, y - 5), (734, y + 5)], 5, C("#c62f36"))
        cv.polyline([(734, y - 5), (724, y + 5)], 5, C("#c62f36"))
    cv.ellipse(815, 918, 130, 26, C("#a9c2e2"), alpha=0.6)   # shadow
    # legs + boots (one foot tapping)
    cv.capsule(786, 782, 778, 884, 54, red)
    cv.capsule(848, 782, 862, 884, 54, red)
    cv.rrect(736, 882, 82, 36, 14, C("#2b2b33"))
    cv.rrect(832, 882, 88, 36, 14, C("#2b2b33"))
    for r in (26, 42):
        cv.arc(736, 900, r, r * 0.7, 150, 235, 6, C("#7d97bd"))
    # body
    cv.ellipse(815, 678, 108, 144, red)
    cv.ellipse(815, 724, 96, 104, C("#9e2129"), alpha=0.35)
    cv.capsule(815, 566, 815, 800, 28, white)                 # fur trim
    cv.rrect(716, 700, 198, 44, 16, C("#2b2b33"))             # belt
    cv.rrect(788, 702, 54, 40, 8, C("#f2b33d"))
    cv.rrect(800, 711, 30, 22, 5, C("#2b2b33"))
    # arms akimbo
    cv.capsule(738, 606, 662, 682, 50, red)
    cv.capsule(662, 682, 738, 728, 46, red)
    cv.circle(736, 728, 25, white)
    cv.circle(728, 734, 17, skin)
    cv.capsule(892, 606, 966, 680, 50, red)
    cv.capsule(966, 680, 892, 728, 46, red)
    cv.circle(894, 728, 25, white)
    cv.circle(902, 734, 17, skin)
    # beard + face
    cv.ellipse(815, 552, 82, 92, white)
    cv.circle(815, 474, 74, skin)
    cv.ellipse(815, 548, 80, 88, white)
    cv.ellipse(782, 518, 38, 19, white, rot=16)               # moustache
    cv.ellipse(848, 518, 38, 19, white, rot=-16)
    cv.circle(815, 500, 17, C("#e88f7a"))                     # nose
    cv.ellipse(762, 496, 17, 11, C("#f2a0a0"), alpha=0.7)
    cv.ellipse(868, 496, 17, 11, C("#f2a0a0"), alpha=0.7)
    for ex in (788, 840):                                     # eyes on reindeer
        cv.ellipse(ex, 468, 16, 18, C("#ffffff"))
        cv.circle(ex - 6, 470, 7, C("#2b2b33"))
        cv.circle(ex - 8, 466, 2.4, C("#ffffff"))
    cv.arc(815, 556, 22, 14, 205, 335, 7, C("#b9b9ae"))       # frown in beard
    # hat
    cv.poly([(748, 448), (796, 348), (884, 372), (916, 462),
             (880, 486), (856, 440), (762, 462)], red)
    cv.rrect(740, 424, 152, 38, 19, white)
    cv.circle(908, 482, 27, white)
    cv.capsule(762, 452, 802, 466, 12, C("#d8d8ce"))          # stern brows
    cv.capsule(868, 452, 828, 466, 12, C("#d8d8ce"))


def foreground(cv):
    # alarm clock, snoozed at midnight
    cv.circle(578, 872, 56, C("#c62f36"))
    cv.circle(578, 872, 46, C("#fdf6e0"))
    cv.circle(540, 820, 17, C("#f2b33d"))
    cv.circle(616, 820, 17, C("#f2b33d"))
    cv.capsule(552, 912, 538, 940, 10, C("#2b2b33"))
    cv.capsule(604, 912, 618, 940, 10, C("#2b2b33"))
    for i in range(12):
        a = math.radians(i * 30)
        cv.circle(578 + 37 * math.cos(a), 872 + 37 * math.sin(a),
                  3.4, C("#2b2b33"))
    cv.capsule(578, 872, 578, 840, 8, C("#2b2b33"))           # midnight
    cv.capsule(578, 872, 600, 884, 8, C("#2b2b33"))
    cv.circle(578, 872, 6, C("#c62f36"))
    # little wooden sign: the whole excuse
    cv.rect(238, 884, 20, 118, C("#6e4a2f"))
    cv.rrect(36, 828, 486, 92, 18, C("#6e4a2f"))
    cv.rrect(44, 836, 470, 76, 14, C("#96603a"))
    for nx in (66, 492):
        cv.circle(nx, 874, 6, C("#4a3220"))
    msg = "5 MORE MINUTES..."
    size = 30
    tw = cv.text_width(msg, size)
    cv.text(msg, 279 - tw / 2 + 3, 856 + 3, size, C("#5a3d26"))
    cv.text(msg, 279 - tw / 2, 856, size, C("#fdf6e0"))
    # falling snow
    rng = random.Random(99)
    for _ in range(90):
        cv.circle(rng.uniform(0, 1024), rng.uniform(0, 1024),
                  rng.uniform(2, 5), C("#ffffff"), alpha=0.75)


def draw():
    cv = Canvas()
    background(cv)
    presents(cv)
    reindeer(cv)
    santa(cv)
    foreground(cv)
    return cv


def downsample(cv):
    """Box-average the 2048 canvas down to 1024 RGB rows."""
    px = cv.px
    rows = []
    for y in range(1024):
        row = bytearray(1024 * 3)
        base0 = (2 * y) * W * 3
        base1 = (2 * y + 1) * W * 3
        for x in range(1024):
            i0 = base0 + x * 6
            i1 = base1 + x * 6
            o = x * 3
            row[o] = (px[i0] + px[i0 + 3] + px[i1] + px[i1 + 3]) >> 2
            row[o + 1] = (px[i0 + 1] + px[i0 + 4] + px[i1 + 1] +
                          px[i1 + 4]) >> 2
            row[o + 2] = (px[i0 + 2] + px[i0 + 5] + px[i1 + 2] +
                          px[i1 + 5]) >> 2
        rows.append(bytes(row))
    return rows


def write_png(rows, path):
    raw = b"".join(b"\x00" + r for r in rows)

    def chunk(tag, data):
        c = struct.pack(">I", len(data)) + tag + data
        return c + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    png = (b"\x89PNG\r\n\x1a\n"
           + chunk(b"IHDR", struct.pack(">IIBBBBB", 1024, 1024, 8, 2,
                                        0, 0, 0))
           + chunk(b"IDAT", zlib.compress(raw, 9))
           + chunk(b"IEND", b""))
    with open(path, "wb") as f:
        f.write(png)
    return len(png)


def main():
    rows = downsample(draw())
    try:
        os.makedirs("/output", exist_ok=True)
        out = "/output/entry.png"
        size = write_png(rows, out)
    except OSError:
        out = "./entry.png"
        size = write_png(rows, out)
    print(f"wrote {out} 1024x1024 {size} bytes")


if __name__ == "__main__":
    main()
