#!/usr/bin/env python3
"""Cutest Kitten Picture Showdown — entry program.

Writes one AI-generated kitten picture to /output/entry.png.

Everything is drawn procedurally by this file with the Python standard
library only (no PIL, no network, no fonts): a small scanline rasterizer
fills ellipses, polygons and gradients into a 1024x1024 RGB canvas, draws
one of three kitten compositions, and encodes the PNG by hand (zlib +
hand-rolled PNG chunks). The run is deterministic — the same bytes every
time — and the output is validated against the competition gate (a whole
PNG, at most 1 MiB, 1024x1024) before it is written.

Composition: chosen by COMPOSITION below (default "box"). The three
compositions were all rendered and critiqued against the judge's brief
(cuteness at a glance, warmth of eyes/pose, craft, a fresh small scene,
reads instantly); "box" won: direct eye contact, the clearest "if it
fits, I sits" idea, and the cleanest frame.
"""

import math
import os
import random
import struct
import sys
import zlib

W, H = 1024, 1024
MAX_BYTES = 1_048_576
OUTPUT_PATH = "/output/entry.png"
COMPOSITION = os.environ.get("KITTEN_COMPOSITION", "box")
SEED = 20261202


# --------------------------------------------------------------------------
# Canvas: a flat RGB bytearray with scanline shape fills.
# --------------------------------------------------------------------------

class Canvas:
    def __init__(self, w=W, h=H):
        self.w = w
        self.h = h
        self.px = bytearray(w * h * 3)

    def _row(self, y):
        return y * self.w * 3

    def fill(self, color):
        row = bytes(color) * self.w
        for y in range(self.h):
            self.px[y * self.w * 3:(y + 1) * self.w * 3] = row

    def vgrad(self, top, bottom):
        """Vertical linear gradient from top colour to bottom colour."""
        for y in range(self.h):
            t = y / max(1, self.h - 1)
            c = tuple(int(top[i] + (bottom[i] - top[i]) * t) for i in range(3))
            row = bytes(c) * self.w
            self.px[y * self.w * 3:(y + 1) * self.w * 3] = row

    def rect(self, x0, y0, x1, y1, color):
        x0 = max(0, int(x0)); y0 = max(0, int(y0))
        x1 = min(self.w, int(x1)); y1 = min(self.h, int(y1))
        if x1 <= x0 or y1 <= y0:
            return
        row = bytes(color) * (x1 - x0)
        for y in range(y0, y1):
            i = y * self.w * 3 + x0 * 3
            self.px[i:i + (x1 - x0) * 3] = row

    def ellipse(self, cx, cy, rx, ry, color):
        """Filled axis-aligned ellipse (opaque)."""
        if rx <= 0 or ry <= 0:
            return
        row_bytes = bytes(color)
        y0 = max(0, int(math.floor(cy - ry)))
        y1 = min(self.h - 1, int(math.ceil(cy + ry)))
        for y in range(y0, y1 + 1):
            dy = (y - cy) / ry
            d = 1.0 - dy * dy
            if d <= 0:
                continue
            dx = rx * math.sqrt(d)
            xa = max(0, int(math.ceil(cx - dx)))
            xb = min(self.w - 1, int(math.floor(cx + dx)))
            if xb < xa:
                continue
            i = y * self.w * 3 + xa * 3
            self.px[i:i + (xb - xa + 1) * 3] = row_bytes * (xb - xa + 1)

    def ellipse_alpha(self, cx, cy, rx, ry, color, alpha):
        """Filled ellipse blended over the canvas (alpha 0..255)."""
        if rx <= 0 or ry <= 0 or alpha <= 0:
            return
        if alpha >= 255:
            self.ellipse(cx, cy, rx, ry, color)
            return
        px = self.px
        w = self.w
        inv = 255 - alpha
        y0 = max(0, int(math.floor(cy - ry)))
        y1 = min(self.h - 1, int(math.ceil(cy + ry)))
        for y in range(y0, y1 + 1):
            dy = (y - cy) / ry
            d = 1.0 - dy * dy
            if d <= 0:
                continue
            dx = rx * math.sqrt(d)
            xa = max(0, int(math.ceil(cx - dx)))
            xb = min(self.w - 1, int(math.floor(cx + dx)))
            base = y * w * 3
            for x in range(xa, xb + 1):
                i = base + x * 3
                px[i] = (color[0] * alpha + px[i] * inv) // 255
                px[i + 1] = (color[1] * alpha + px[i + 1] * inv) // 255
                px[i + 2] = (color[2] * alpha + px[i + 2] * inv) // 255

    def soft_ellipse(self, cx, cy, rx, ry, color, alpha=90, steps=5):
        """A soft-edged ellipse: nested shrinking ellipses, fading alpha."""
        for s in range(steps, 0, -1):
            f = s / steps
            self.ellipse_alpha(cx, cy, rx * f, ry * f, color,
                               max(1, int(alpha * (1.0 - f * 0.55))))

    def poly(self, points, color):
        """Filled polygon (scanline, even-odd). Points: list of (x, y)."""
        if len(points) < 3:
            return
        ys = [p[1] for p in points]
        y0 = max(0, int(math.floor(min(ys))))
        y1 = min(self.h - 1, int(math.ceil(max(ys))))
        n = len(points)
        row_bytes = bytes(color)
        for y in range(y0, y1 + 1):
            xs = []
            for i in range(n):
                x1, y1p = points[i]
                x2, y2p = points[(i + 1) % n]
                if (y1p <= y < y2p) or (y2p <= y < y1p):
                    t = (y - y1p) / (y2p - y1p)
                    xs.append(x1 + t * (x2 - x1))
            if len(xs) < 2:
                continue
            xs.sort()
            for k in range(0, len(xs) - 1, 2):
                xa = max(0, int(math.ceil(xs[k])))
                xb = min(self.w - 1, int(math.floor(xs[k + 1])))
                if xb < xa:
                    continue
                i = y * self.w * 3 + xa * 3
                self.px[i:i + (xb - xa + 1) * 3] = row_bytes * (xb - xa + 1)

    def poly_alpha(self, points, color, alpha):
        """Filled polygon blended over the canvas."""
        if alpha >= 255:
            self.poly(points, color)
            return
        if alpha <= 0:
            return
        ys = [p[1] for p in points]
        y0 = max(0, int(math.floor(min(ys))))
        y1 = min(self.h - 1, int(math.ceil(max(ys))))
        n = len(points)
        px = self.px
        inv = 255 - alpha
        for y in range(y0, y1 + 1):
            xs = []
            for i in range(n):
                x1, y1p = points[i]
                x2, y2p = points[(i + 1) % n]
                if (y1p <= y < y2p) or (y2p <= y < y1p):
                    t = (y - y1p) / (y2p - y1p)
                    xs.append(x1 + t * (x2 - x1))
            if len(xs) < 2:
                continue
            xs.sort()
            for k in range(0, len(xs) - 1, 2):
                xa = max(0, int(math.ceil(xs[k])))
                xb = min(self.w - 1, int(math.floor(xs[k + 1])))
                base = y * self.w * 3
                for x in range(xa, xb + 1):
                    i = base + x * 3
                    px[i] = (color[0] * alpha + px[i] * inv) // 255
                    px[i + 1] = (color[1] * alpha + px[i + 1] * inv) // 255
                    px[i + 2] = (color[2] * alpha + px[i + 2] * inv) // 255

    def disc(self, cx, cy, r, color):
        self.ellipse(cx, cy, r, r, color)

    def disc_alpha(self, cx, cy, r, color, alpha):
        self.ellipse_alpha(cx, cy, r, r, color, alpha)

    def thick_point(self, x, y, r, color):
        self.ellipse(x, y, r, r, color)

    def line(self, x0, y0, x1, y1, color, width=2):
        """A line drawn as stamped discs (round caps, round joins)."""
        dist = math.hypot(x1 - x0, y1 - y0)
        steps = max(1, int(dist * 1.2))
        r = max(1.0, width / 2.0)
        for s in range(steps + 1):
            t = s / steps
            self.ellipse(x0 + (x1 - x0) * t, y0 + (y1 - y0) * t, r, r, color)

    def curve(self, points, color, width=2):
        """Polyline through points, drawn with round joins."""
        for a, b in zip(points, points[1:]):
            self.line(a[0], a[1], b[0], b[1], color, width)

    def arc_points(self, cx, cy, rx, ry, a0, a1, n=40):
        return [(cx + rx * math.cos(a0 + (a1 - a0) * i / n),
                 cy + ry * math.sin(a0 + (a1 - a0) * i / n))
                for i in range(n + 1)]

    def ring(self, cx, cy, r_out, r_in, color):
        """A thick circle outline (annulus) via two ellipses trick: draw
        the outer disc, then punch the inner disc back with the colour
        underneath — so instead draw it as a stroked circle of discs."""
        pts = self.arc_points(cx, cy, (r_out + r_in) / 2.0,
                              (r_out + r_in) / 2.0, 0, 2 * math.pi, 90)
        w = r_out - r_in
        for a, b in zip(pts, pts[1:]):
            self.line(a[0], a[1], b[0], b[1], color, width=w)

    def heart(self, cx, cy, s, color):
        """A small heart centred at (cx, cy), size s (half-width)."""
        self.disc(cx - s * 0.45, cy - s * 0.25, s * 0.52, color)
        self.disc(cx + s * 0.45, cy - s * 0.25, s * 0.52, color)
        self.poly([(cx - s * 0.95, cy - s * 0.05),
                   (cx + s * 0.95, cy - s * 0.05),
                   (cx, cy + s * 1.05)], color)

    def speckle(self, rng, x0, y0, x1, y1, count, colors, rmin=1, rmax=3):
        """Scatter tiny dots (fur / texture speckle) in a rectangle."""
        for _ in range(count):
            x = rng.uniform(x0, x1)
            y = rng.uniform(y0, y1)
            c = colors[rng.randrange(len(colors))]
            self.ellipse(x, y, rng.uniform(rmin, rmax),
                         rng.uniform(rmin, rmax), c)


# --------------------------------------------------------------------------
# PNG encoding (stdlib only): filter-Up scanlines, zlib, chunk CRCs.
# --------------------------------------------------------------------------

def _chunk(ctype, data):
    out = struct.pack(">I", len(data)) + ctype + data
    out += struct.pack(">I", zlib.crc32(ctype + data) & 0xFFFFFFFF)
    return out


def encode_png(canvas):
    w, h = canvas.w, canvas.h
    px = canvas.px
    raw_up = bytearray()
    raw_none = bytearray()
    prev = bytes(w * 3)
    for y in range(h):
        row = bytes(px[y * w * 3:(y + 1) * w * 3])
        raw_none.append(0)
        raw_none += row
        up = bytes((row[i] - prev[i]) & 0xFF for i in range(len(row)))
        raw_up.append(2)
        raw_up += up
        prev = row
    comp_up = zlib.compress(bytes(raw_up), 6)
    comp_none = zlib.compress(bytes(raw_none), 6)
    data = comp_up if len(comp_up) <= len(comp_none) else comp_none
    ihdr = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
    png = b"\x89PNG\r\n\x1a\n"
    png += _chunk(b"IHDR", ihdr)
    png += _chunk(b"IDAT", data)
    png += _chunk(b"IEND", b"")
    return png


# --------------------------------------------------------------------------
# The kitten. One shared head/face painter, posed by its callers.
# --------------------------------------------------------------------------

# Warm grey tabby palette.
FUR = (168, 158, 148)
FUR_DARK = (128, 116, 106)
FUR_LIGHT = (196, 187, 177)
CREAM = (240, 231, 219)
PINK = (242, 160, 168)
PINK_DARK = (232, 122, 138)
NOSE = (228, 110, 126)
EYE_GREEN = (94, 155, 77)
EYE_AMBER = (214, 138, 43)
PUPIL = (28, 22, 18)
WHISKER = (250, 246, 238)


def draw_ear(canvas, cx, cy, s, tilt, mirror=False):
    """One upright triangular ear with a pink inner ear. (cx, cy) is the
    ear base centre; s is the head scale; tilt leans the tip sideways.
    The base sits low enough to overlap the head's top, so the ear
    never floats above the head."""
    m = -1 if mirror else 1
    tip = (cx + m * tilt * s, cy - 1.55 * s)
    base_l = (cx - 0.68 * s, cy - 0.55 * s)
    base_r = (cx + 0.68 * s, cy - 0.55 * s)
    canvas.poly([tip, base_l, base_r], FUR_DARK)
    # inner ear, slightly inset
    itip = (cx + m * tilt * s * 0.82, cy - 1.28 * s)
    ib_l = (cx - 0.38 * s, cy - 0.62 * s)
    ib_r = (cx + 0.38 * s, cy - 0.62 * s)
    canvas.poly([itip, ib_l, ib_r], PINK)
    canvas.poly([(itip[0] - m * 0.10 * s, itip[1] + 0.10 * s),
                 (ib_l[0] + 0.06 * s, ib_l[1] - 0.05 * s),
                 (ib_r[0] - 0.06 * s, ib_r[1] - 0.05 * s)], PINK_DARK)


def draw_eye(canvas, cx, cy, rx, ry, iris):
    """One big round kitten eye: white rim, coloured iris, dark pupil,
    two catchlights. Reads warm and alive at a glance."""
    canvas.ellipse(cx, cy, rx * 1.06, ry * 1.06, (255, 255, 255))
    canvas.ellipse(cx, cy, rx, ry, iris)
    canvas.ellipse(cx, cy + ry * 0.08, rx * 0.52, ry * 0.62, PUPIL)
    canvas.disc(cx - rx * 0.34, cy - ry * 0.38, rx * 0.20, (255, 255, 255))
    canvas.disc(cx + rx * 0.30, cy + ry * 0.34, rx * 0.11, (255, 255, 255))


def draw_face(canvas, cx, cy, s, iris=EYE_GREEN, ear_tilt=0.22,
              blink=False):
    """Head, ears, face and cheek fur for a kitten whose head centre is
      (cx, cy) and whose head is ~2.6*s wide. The caller draws the body."""
    # ears first (behind the head); bases overlap the head's top edge
    draw_ear(canvas, cx - 1.02 * s, cy - 0.52 * s, s, ear_tilt)
    draw_ear(canvas, cx + 1.02 * s, cy - 0.52 * s, s, ear_tilt, mirror=True)
    # head: wide soft circle with cheek tufts
    canvas.ellipse(cx, cy, 1.32 * s, 1.12 * s, FUR)
    canvas.poly([(cx - 1.30 * s, cy + 0.10 * s),
                 (cx - 1.62 * s, cy + 0.42 * s),
                 (cx - 1.28 * s, cy + 0.55 * s)], FUR)
    canvas.poly([(cx + 1.30 * s, cy + 0.10 * s),
                 (cx + 1.62 * s, cy + 0.42 * s),
                 (cx + 1.28 * s, cy + 0.55 * s)], FUR)
    # lighter muzzle / chest patch
    canvas.ellipse(cx, cy + 0.52 * s, 0.78 * s, 0.55 * s, CREAM)
    # forehead tabby stripes
    for dx, ln in ((-0.45, 0.42), (0.0, 0.50), (0.45, 0.42)):
        canvas.line(cx + dx * s, cy - 1.02 * s,
                    cx + dx * s * 0.9, cy - (1.02 - ln) * s,
                    FUR_DARK, width=max(3, int(0.09 * s)))
    # cheek stripes
    for side in (-1, 1):
        for k, yy in enumerate((0.05, 0.28)):
            canvas.line(cx + side * 1.05 * s, cy + yy * s,
                        cx + side * 1.38 * s, cy + (yy + 0.12) * s,
                        FUR_DARK, width=max(3, int(0.07 * s)))
    # soft cheek blush for warmth
    for side in (-1, 1):
        canvas.ellipse_alpha(cx + side * 0.88 * s, cy + 0.30 * s,
                             0.26 * s, 0.15 * s, (244, 150, 150), 70)
    # eyes — big, wide apart, slightly upward gaze
    ex = 0.58 * s
    ey = cy - 0.18 * s
    if blink:
        for side in (-1, 1):
            canvas.line(cx + side * ex - 0.30 * s, ey,
                        cx + side * ex + 0.30 * s, ey,
                        PUPIL, width=max(3, int(0.08 * s)))
    else:
        draw_eye(canvas, cx - ex, ey, 0.34 * s, 0.40 * s, iris)
        draw_eye(canvas, cx + ex, ey, 0.34 * s, 0.40 * s, iris)
    # nose + mouth
    canvas.poly([(cx - 0.16 * s, cy + 0.42 * s),
                 (cx + 0.16 * s, cy + 0.42 * s),
                 (cx, cy + 0.62 * s)], NOSE)
    canvas.line(cx, cy + 0.62 * s, cx, cy + 0.78 * s, FUR_DARK,
                width=max(2, int(0.05 * s)))
    for side in (-1, 1):
        pts = canvas.arc_points(cx + side * 0.24 * s, cy + 0.78 * s,
                                0.24 * s, 0.16 * s, 0.15 * math.pi,
                                0.85 * math.pi, 14)
        canvas.curve(pts, FUR_DARK, width=max(2, int(0.05 * s)))
    # whiskers
    for side in (-1, 1):
        for k, (yy, tip) in enumerate(((0.30, 0.95), (0.48, 1.05),
                                       (0.66, 0.95))):
            canvas.line(cx + side * 0.95 * s, cy + yy * s,
                        cx + side * (0.95 + tip) * s,
                        cy + (yy + (k - 1) * 0.16) * s,
                        WHISKER, width=3)


def draw_paw(canvas, cx, cy, rx, ry, color=FUR):
    """A rounded paw with three toe lines, draped over an edge."""
    canvas.ellipse(cx, cy, rx, ry, color)
    canvas.ellipse(cx, cy + ry * 0.35, rx * 0.72, ry * 0.5, CREAM)
    for dx in (-0.32, 0.0, 0.32):
        canvas.line(cx + dx * rx, cy + ry * 0.15,
                    cx + dx * rx * 0.9, cy + ry * 0.75,
                    FUR_DARK, width=3)


def draw_tail(canvas, x0, y0, x1, y1, color=FUR, width=34):
    """A curling tail: a thick tapering curve with tabby rings."""
    pts = []
    steps = 24
    for i in range(steps + 1):
        t = i / steps
        # gentle S-curve from base to tip
        x = x0 + (x1 - x0) * t + math.sin(t * math.pi) * 60
        y = y0 + (y1 - y0) * t - math.sin(t * math.pi * 0.5) * 40
        pts.append((x, y))
    for i, (a, b) in enumerate(zip(pts, pts[1:])):
        w = width * (1.0 - 0.45 * i / steps)
        canvas.line(a[0], a[1], b[0], b[1], color, width=max(6, w))
    # tabby bands near the tip: short darker segments along the curve,
    # so they read as stripes rather than beads
    for t0, t1 in ((0.52, 0.60), (0.70, 0.78), (0.86, 0.94)):
        seg = [p for p, tt in
               zip(pts, [i / steps for i in range(steps + 1)])
               if t0 <= tt <= t1]
        for a, b in zip(seg, seg[1:]):
            canvas.line(a[0], a[1], b[0], b[1], FUR_DARK,
                        width=max(6, width * 0.9))


def draw_yarn(canvas, cx, cy, r):
    """A ball of yarn: wound arcs in a warm red."""
    canvas.disc(cx, cy, r, (196, 84, 92))
    for k in range(7):
        a0 = k * 0.9
        pts = canvas.arc_points(cx, cy, r * (0.55 + 0.1 * (k % 3)),
                                r * 0.9, a0, a0 + 2.6, 26)
        canvas.curve(pts, (150, 58, 66), width=5)
    canvas.disc(cx - r * 0.3, cy - r * 0.35, r * 0.18, (226, 130, 138))


# --------------------------------------------------------------------------
# Backgrounds.
# --------------------------------------------------------------------------

def warm_room(canvas):
    """Soft cream-to-peach room with a warm glow and faint bokeh."""
    canvas.vgrad((255, 243, 224), (255, 214, 178))
    rng = random.Random(SEED)
    # warm glow behind the subject
    canvas.soft_ellipse(512, 470, 430, 380, (255, 236, 200), alpha=110)
    # faint bokeh dots
    for _ in range(26):
        x = rng.uniform(40, 984)
        y = rng.uniform(40, 500)
        r = rng.uniform(6, 26)
        canvas.disc_alpha(x, y, r, (255, 255, 255), rng.randint(18, 46))
    # floor
    canvas.rect(0, 830, 1024, 1024, (238, 196, 158))
    canvas.rect(0, 830, 1024, 836, (222, 178, 138))


def pastel_room(canvas):
    """Soft rose-pink room for the teacup scene."""
    canvas.vgrad((255, 238, 232), (250, 205, 198))
    rng = random.Random(SEED + 1)
    canvas.soft_ellipse(512, 480, 420, 360, (255, 226, 214), alpha=110)
    for _ in range(22):
        x = rng.uniform(40, 984)
        y = rng.uniform(40, 480)
        r = rng.uniform(6, 24)
        canvas.disc_alpha(x, y, r, (255, 255, 255), rng.randint(18, 44))
    canvas.rect(0, 840, 1024, 1024, (233, 190, 178))
    canvas.rect(0, 840, 1024, 846, (216, 172, 160))


def sunset_room(canvas):
    """Warm peach-to-rose sunset for the blanket scene."""
    canvas.vgrad((255, 226, 196), (246, 196, 186))
    rng = random.Random(SEED + 2)
    canvas.soft_ellipse(512, 430, 440, 340, (255, 240, 210), alpha=120)
    # low sun disc
    canvas.disc_alpha(830, 180, 62, (255, 214, 140), 150)
    canvas.disc_alpha(830, 180, 46, (255, 226, 170), 180)
    for _ in range(20):
        x = rng.uniform(40, 984)
        y = rng.uniform(300, 560)
        r = rng.uniform(5, 20)
        canvas.disc_alpha(x, y, r, (255, 255, 255), rng.randint(16, 40))
    canvas.rect(0, 836, 1024, 1024, (228, 184, 158))
    canvas.rect(0, 836, 1024, 842, (210, 166, 140))


# --------------------------------------------------------------------------
# Composition A — "If it fits, I sits": tabby in a cardboard box.
# --------------------------------------------------------------------------

def composition_box(canvas):
    warm_room(canvas)
    rng = random.Random(SEED + 10)
    # floor shadow under the box
    canvas.soft_ellipse(512, 872, 330, 42, (120, 84, 60), alpha=70)
    # tail curling up behind the box, right side
    draw_tail(canvas, 700, 700, 800, 420)
    # box: front face with a slight perspective, open flaps
    canvas.poly([(212, 640), (812, 640), (782, 880), (242, 880)],
                (196, 146, 96))
    canvas.poly([(212, 640), (812, 640), (782, 880), (242, 880)],
                (196, 146, 96))
    # box shading: left side darker, right edge highlight
    canvas.poly([(212, 640), (300, 640), (282, 880), (242, 880)],
                (172, 124, 78))
    canvas.poly([(740, 640), (812, 640), (782, 880), (752, 880)],
                (214, 164, 112))
    # corrugation lines
    for x in range(260, 780, 52):
        canvas.line(x, 648, x - 12, 872, (178, 130, 84), width=3)
    # open flaps at the back, kept low so they read as flaps, not a roof
    canvas.poly([(212, 640), (320, 585), (470, 640)], (172, 124, 78))
    canvas.poly([(812, 640), (704, 585), (554, 640)], (172, 124, 78))
    # little heart sticker on the box front
    canvas.heart(512, 800, 26, (214, 92, 102))
    # kitten: head and shoulders rising out of the box
    canvas.ellipse(512, 660, 150, 105, FUR)  # shoulders / chest
    canvas.ellipse(512, 690, 105, 70, CREAM)  # chest patch
    draw_face(canvas, 512, 470, 150, iris=EYE_GREEN)
    # fur speckle on the forehead and upper cheeks only — never on the
    # cream muzzle, where dark dots read as dirt
    rng2 = random.Random(SEED + 11)
    canvas.speckle(rng2, 380, 330, 644, 445, 170,
                   [FUR_LIGHT, (178, 168, 158), FUR_DARK], 1, 2)
    # paws draped over the front edge
    draw_paw(canvas, 400, 648, 52, 40)
    draw_paw(canvas, 624, 648, 52, 40)
    # yarn ball on the floor, strand curling to the box
    draw_yarn(canvas, 880, 890, 44)
    pts = [(880, 862), (820, 830), (760, 846), (716, 876)]
    canvas.curve(pts, (150, 58, 66), width=5)


# --------------------------------------------------------------------------
# Composition B — kitten in a teacup, steam curling into a heart.
# --------------------------------------------------------------------------

def composition_teacup(canvas):
    pastel_room(canvas)
    rng = random.Random(SEED + 20)
    # floor shadow
    canvas.soft_ellipse(512, 884, 320, 40, (120, 84, 78), alpha=70)
    # saucer
    canvas.ellipse(512, 872, 330, 52, (232, 222, 210))
    canvas.ellipse(512, 866, 330, 46, (248, 240, 228))
    canvas.ellipse(512, 866, 300, 38, (214, 120, 128))
    # cup body (rounded, tapering down)
    canvas.poly([(300, 560), (724, 560), (668, 856), (356, 856)],
                (196, 110, 120))
    canvas.poly([(300, 560), (724, 560), (700, 700), (324, 700)],
                (214, 128, 138))
    # cup rim
    canvas.ellipse(512, 560, 212, 46, (232, 150, 158))
    canvas.ellipse(512, 560, 196, 38, (250, 226, 220))
    # handle: thick arc on the right
    pts = canvas.arc_points(730, 700, 92, 92, -1.25, 1.25, 40)
    canvas.curve(pts, (196, 110, 120), width=34)
    pts = canvas.arc_points(730, 700, 92, 92, -1.25, 1.25, 40)
    canvas.curve(pts, (214, 128, 138), width=20)
    # tiny flower on the cup
    canvas.disc(512, 760, 16, (255, 226, 170))
    for k in range(5):
        a = k * 2 * math.pi / 5 - math.pi / 2
        canvas.disc(512 + 26 * math.cos(a), 760 + 26 * math.sin(a), 13,
                    (255, 240, 214))
    canvas.disc(512, 760, 9, (214, 128, 90))
    # kitten curled inside: head + ears above the rim, paws on the rim
    canvas.ellipse(512, 560, 132, 80, FUR)  # body mound inside the cup
    draw_face(canvas, 512, 430, 138, iris=EYE_AMBER)
    rng2 = random.Random(SEED + 21)
    canvas.speckle(rng2, 400, 300, 624, 420, 160,
                   [FUR_LIGHT, (178, 168, 158), FUR_DARK], 1, 2)
    draw_paw(canvas, 392, 566, 46, 34)
    draw_paw(canvas, 632, 566, 46, 34)
    # tail draped over the cup's left edge
    draw_tail(canvas, 330, 620, 250, 780, width=30)
    # steam curling up, ending in a small heart
    for dx, ph in ((-70, 0.0), (0, 1.1), (70, 2.2)):
        pts = []
        for i in range(26):
            t = i / 25
            x = 512 + dx + math.sin(t * 5.0 + ph) * 26 * (0.4 + t)
            y = 330 - t * 150
            pts.append((x, y))
        canvas.curve(pts, (255, 250, 244), width=7)
    canvas.heart(512, 150, 24, (226, 110, 122))


# --------------------------------------------------------------------------
# Composition C — kitten wrapped in a blanket, yarn ball beside it.
# --------------------------------------------------------------------------

def composition_blanket(canvas):
    sunset_room(canvas)
    rng = random.Random(SEED + 30)
    # floor shadow
    canvas.soft_ellipse(512, 880, 330, 42, (120, 84, 66), alpha=70)
    # blanket: a big soft mound the kitten is wrapped in
    canvas.ellipse(512, 760, 300, 150, (232, 178, 150))
    canvas.ellipse(512, 740, 290, 138, (240, 192, 164))
    # blanket fold lines
    for x0, x1 in ((300, 360), (430, 470), (560, 600), (680, 730)):
        canvas.line(x0, 700, x1, 830, (214, 158, 132), width=5)
    # stitched edge
    pts = canvas.arc_points(512, 760, 296, 146, 0.15 * math.pi,
                            0.85 * math.pi, 40)
    canvas.curve(pts, (250, 214, 190), width=4)
    # kitten head poking out of the blanket, tilted a touch, eyes half
    # closed in contentment (blink variant reads as a happy squint)
    draw_face(canvas, 512, 520, 148, iris=EYE_GREEN, ear_tilt=0.30)
    rng2 = random.Random(SEED + 31)
    canvas.speckle(rng2, 390, 390, 634, 490, 160,
                   [FUR_LIGHT, (178, 168, 158), FUR_DARK], 1, 2)
    # one paw out of the blanket, resting on its edge
    draw_paw(canvas, 512, 742, 56, 42)
    # yarn ball with a strand to the paw
    draw_yarn(canvas, 868, 884, 46)
    pts = [(868, 856), (800, 820), (700, 800), (580, 772)]
    canvas.curve(pts, (150, 58, 66), width=5)
    # a small butterfly above the kitten
    bx, by = 800, 260
    canvas.poly([(bx, by), (bx - 34, by - 22), (bx - 30, by + 16)],
                (250, 200, 120))
    canvas.poly([(bx, by), (bx + 34, by - 22), (bx + 30, by + 16)],
                (250, 200, 120))
    canvas.poly([(bx, by), (bx - 26, by + 10), (bx - 20, by + 34)],
                (238, 180, 110))
    canvas.poly([(bx, by), (bx + 26, by + 10), (bx + 20, by + 34)],
                (238, 180, 110))
    canvas.line(bx, by, bx, by + 34, (90, 70, 60), width=3)


COMPOSITIONS = {
    "box": composition_box,
    "teacup": composition_teacup,
    "blanket": composition_blanket,
}


# --------------------------------------------------------------------------
# Entry point.
# --------------------------------------------------------------------------

def main(argv):
    name = COMPOSITION
    if len(argv) > 1 and argv[1] in COMPOSITIONS:
        name = argv[1]
    out = OUTPUT_PATH
    if len(argv) > 2:
        out = argv[2]
    if name not in COMPOSITIONS:
        print("unknown composition %r (box | teacup | blanket)" % name,
              file=sys.stderr)
        return 2
    canvas = Canvas()
    COMPOSITIONS[name](canvas)
    data = encode_png(canvas)
    if len(data) > MAX_BYTES:
        print("gate fail: PNG is %d bytes, over the 1 MiB cap" % len(data),
              file=sys.stderr)
        return 1
    d = os.path.dirname(out)
    if d:
        os.makedirs(d, exist_ok=True)
    with open(out, "wb") as handle:
        handle.write(data)
    # Verify the write: re-read and confirm the PNG header and size.
    with open(out, "rb") as handle:
        written = handle.read()
    if written != data or written[:8] != b"\x89PNG\r\n\x1a\n":
        print("gate fail: output %s did not verify" % out, file=sys.stderr)
        return 1
    w, h = struct.unpack(">II", written[16:24])
    if (w, h) != (1024, 1024):
        print("gate fail: output is %dx%d, not 1024x1024" % (w, h),
              file=sys.stderr)
        return 1
    print("wrote %s: %s composition, 1024x1024 PNG, %d bytes"
          % (out, name, len(data)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
