"""Module: Night Cities.

A tiny software 3D engine flying a camera around night skylines.
Each city is data - a street grid of box buildings with lit windows,
a per-city accent palette, and landmark masses built from stacked
boxes (a stepped spire for New York, a twin-antenna tower for
Chicago, a pyramid for San Francisco, the Needle for Seattle, a
tapered shard and a bulged gherkin for London). Buildings are dark
masses rimmed in neon outline, the way real towers in Asia are lit.

A city's turn is one segment: the camera fades in far away and
high, dives into a brisk banking orbit that shows the buildings
from every side, then climbs away and fades out - and the next
city's approach begins. Nothing to fetch: refresh_data is the
base no-op. All geometry and window patterns are precomputed per
city at setup; a frame is projection, a painter's sort, and dots.
"""
import math
import random

from PIL import Image, ImageDraw, ImageFont

from .base import Module

W, H = 256, 192
SS = 2  # supersample factor: frames render at 2x and are
# downscaled, so edges glide instead of jumping pixel to pixel
FOCAL = 175.0 * SS

CYAN = (34, 211, 238)
MAGENTA = (244, 114, 182)
GOLD = (251, 191, 36)
VIOLET = (167, 139, 250)
TEAL = (45, 212, 191)
CORAL = (251, 113, 133)

SHADE = {"top": 40, "S": 12, "E": 16, "N": 8, "W": 10}
BG_TOP = (5, 8, 20)
BG_BOT = (13, 20, 38)

SPEEDS = {"relaxed": 1.0 * math.pi, "brisk": 1.5 * math.pi,
          "frantic": 2.0 * math.pi}


def _ss(a, b, x):
    """Smoothstep between a and b."""
    t = max(0.0, min(1.0, (x - a) / (b - a)))
    return t * t * (3 - 2 * t)


def _keyframe(s, keys):
    for i in range(len(keys) - 1):
        s0, v0 = keys[i]
        s1, v1 = keys[i + 1]
        if s0 <= s <= s1:
            return v0 + (v1 - v0) * _ss(s0, s1, s)
    return keys[-1][1]


class _Box:
    """One box mass: 8 corners, 5 drawn faces, precomputed windows.

    faces: (corner indices, kind, [(u, v, rgb, phase), ...]) with
    the corners ordered bottom-left, bottom-right, top-right,
    top-left as seen from outside the face.
    """
    __slots__ = ("corners", "faces", "accent")

    def __init__(self, cx, cz, hw, hd, y0, y1, accent, seed,
                 win_density=0.46):
        self.accent = accent
        c = [(cx - hw, y0, cz - hd), (cx + hw, y0, cz - hd),
             (cx + hw, y0, cz + hd), (cx - hw, y0, cz + hd),
             (cx - hw, y1, cz - hd), (cx + hw, y1, cz - hd),
             (cx + hw, y1, cz + hd), (cx - hw, y1, cz + hd)]
        self.corners = c
        rnd = random.Random(seed)
        self.faces = []
        for idxs, kind in (([4, 5, 6, 7], "top"), ([0, 1, 5, 4], "S"),
                           ([1, 2, 6, 5], "E"), ([2, 3, 7, 6], "N"),
                           ([3, 0, 4, 7], "W")):
            wins = []
            if kind != "top":
                a, b, d = c[idxs[0]], c[idxs[1]], c[idxs[3]]
                width = math.dist(a, b)
                height = math.dist(a, d)
                nu = max(1, int(width / 1.7))
                nv = max(1, int(height / 2.3))
                for iu in range(nu):
                    for iv in range(nv):
                        if rnd.random() > win_density:
                            continue
                        warm = rnd.random() < 0.7
                        col = (255, 176, 92) if warm else (196, 222, 255)
                        wins.append(((iu + 0.5) / nu, (iv + 0.5) / nv,
                                     col, rnd.uniform(0, 6.28)))
            self.faces.append((idxs, kind, wins))


def _landmark(kind, cx, cz, accent, seed):
    """Landmark masses as stacked boxes, in city units."""
    boxes = []
    if kind == "spire":  # New York: stepped tower + antenna
        for i, (hw, y1) in enumerate(((13, 30), (9.5, 38), (6, 45))):
            y0 = (0, 30, 38)[i]
            boxes.append(_Box(cx, cz, hw / 2, hw / 2, y0, y1,
                              accent, seed + i))
        boxes.append(_Box(cx, cz, 0.35, 0.35, 45, 55, accent,
                          seed + 9, win_density=0.0))
    elif kind == "twin":  # Chicago: tall slab, two antennas
        boxes.append(_Box(cx, cz, 5.5, 5.5, 0, 46, accent, seed))
        boxes.append(_Box(cx - 3, cz, 0.35, 0.35, 46, 56, accent,
                          seed + 1, win_density=0.0))
        boxes.append(_Box(cx + 3, cz, 0.35, 0.35, 46, 56, accent,
                          seed + 2, win_density=0.0))
    elif kind == "pyramid":  # San Francisco: terraced pyramid
        steps = 9
        for i in range(steps):
            hw = 5.6 * (1 - i / steps) + 0.7
            boxes.append(_Box(cx, cz, hw, hw, i * 4.7, (i + 1) * 4.7,
                              accent, seed + i))
    elif kind == "shard":  # London: slimmer, taller pyramid
        steps = 10
        for i in range(steps):
            hw = 4.4 * (1 - i / steps) + 0.5
            boxes.append(_Box(cx, cz, hw, hw, i * 4.4, (i + 1) * 4.4,
                              accent, seed + i))
    elif kind == "needle":  # Seattle: tapered stalk, saucer, spike
        for i, hw in enumerate((2.3, 1.7, 1.15)):
            boxes.append(_Box(cx, cz, hw, hw, i * 9.0, (i + 1) * 9.0,
                              accent, seed + i, win_density=0.15))
        for i, (hw, y0, y1) in enumerate(((4.8, 25.5, 27.5),
                                          (6.8, 27.5, 30.0),
                                          (4.8, 30.0, 32.0))):
            boxes.append(_Box(cx, cz, hw, hw, y0, y1, accent,
                              seed + 3 + i, win_density=0.55))
        boxes.append(_Box(cx, cz, 0.4, 0.4, 32.0, 38, accent,
                          seed + 6, win_density=0.0))
    elif kind == "gherkin":  # London: bulged tower
        for i, hw in enumerate((3.2, 4.6, 5.2, 4.4, 2.6)):
            boxes.append(_Box(cx, cz, hw, hw, i * 7.0, (i + 1) * 7.0,
                              accent, seed + i))
    elif kind == "slab":  # Hong Kong: one very tall slab
        boxes.append(_Box(cx, cz, 6.5, 4.5, 0, 48, accent, seed))
    return boxes


# name, seed, grid spacing, height range, accent palette (repeats
# weight the pick), [(landmark kind, grid x, grid z), ...]
CITIES = [
    ("New York", 101, 12, (12, 34),
     [GOLD, GOLD, GOLD, CYAN, CYAN, MAGENTA, VIOLET, TEAL, CORAL],
     [("spire", 0, 0)]),
    ("Chicago", 202, 12, (11, 32),
     [CYAN, CYAN, CYAN, GOLD, GOLD, TEAL, TEAL, VIOLET, CORAL],
     [("twin", -1, 0)]),
    ("San Francisco", 303, 12, (8, 24),
     [CORAL, CORAL, GOLD, GOLD, TEAL, TEAL, CYAN, VIOLET],
     [("pyramid", 0, -1)]),
    ("Seattle", 404, 12, (8, 22),
     [TEAL, TEAL, CYAN, CYAN, VIOLET, VIOLET, GOLD],
     [("needle", 1, 0)]),
    ("Hong Kong", 505, 11, (14, 40),
     [CYAN, CYAN, MAGENTA, MAGENTA, TEAL, TEAL, GOLD, VIOLET],
     [("slab", -1, -1)]),
    ("London", 606, 12, (9, 26),
     [VIOLET, VIOLET, GOLD, GOLD, CYAN, CYAN, TEAL],
     [("shard", 0, 1), ("gherkin", -2, -1)]),
]


def _build_city(spec):
    name, seed, spacing, (hmin, hmax), palette, landmarks = spec
    rnd = random.Random(seed)
    reserved = {(gx, gz) for _k, gx, gz in landmarks}
    boxes = []
    for gx in range(-4, 5):
        for gz in range(-4, 5):
            if (gx, gz) in reserved:
                continue
            cx = gx * spacing + rnd.uniform(-1.2, 1.2)
            cz = gz * spacing + rnd.uniform(-1.2, 1.2)
            dist = math.hypot(gx, gz)
            hgt = max(7.0, rnd.uniform(hmin, hmax)
                      * (1.15 - dist * 0.09))
            boxes.append(_Box(cx, cz, rnd.uniform(3.4, 5.0),
                              rnd.uniform(3.4, 5.0), 0.0, hgt,
                              rnd.choice(palette), rnd.randrange(10 ** 6)))
    for kind, gx, gz in landmarks:
        boxes.extend(_landmark(kind, gx * spacing, gz * spacing,
                               rnd.choice(palette), rnd.randrange(10 ** 6)))
    return {"name": name, "boxes": boxes, "spacing": spacing,
            "seed": seed}


def _build_sky(seed):
    img = Image.new("RGB", (W * SS, H * SS))
    d = ImageDraw.Draw(img)
    for y in range(H * SS):
        t = y / (H * SS)
        d.line([(0, y), (W * SS, y)],
               fill=tuple(int(BG_TOP[i] + (BG_BOT[i] - BG_TOP[i]) * t)
                          for i in range(3)))
    rnd = random.Random(seed)
    for _ in range(46):
        b = rnd.choice([30, 42, 58])
        d.point((rnd.randrange(W * SS), rnd.randrange(0, 80 * SS)),
                fill=(b, b, int(b * 1.25)))
    mx = (30 + rnd.randrange(0, 180)) * SS
    my = (10 + rnd.randrange(0, 26)) * SS
    d.ellipse([mx, my, mx + 17 * SS, my + 17 * SS],
              fill=(188, 198, 210))
    d.ellipse([mx + 5 * SS, my - 3 * SS, mx + 20 * SS, my + 14 * SS],
              fill=BG_TOP)
    return img


class NightCitiesModule(Module):
    name = "nightcities"
    title = "Night Cities"
    tick_s = 0.05  # 20 fps target; the loop runs as fast as draws allow
    PERSIST = ("_city_idx",)

    def setup(self, config):
        super().setup(config)
        self._cities = [_build_city(spec) for spec in CITIES]
        self._skies = [_build_sky(spec[1]) for spec in CITIES]
        self._city_idx = 0
        self._seg_t = 0.0
        self._sweep = SPEEDS["brisk"]
        self._ang_tables = {name: self._angle_table(sweep)
                            for name, sweep in SPEEDS.items()}
        self.dot_count = len(self._cities[0]["boxes"])


    @staticmethod
    def _angle_table(sweep, n=300):
        """Cumulative camera angle for a segment, from a trapezoidal
        velocity profile: the flight eases in over the first 15%,
        holds a constant rate through the orbit, and eases out over
        the last 15% - so the orbit itself turns at one steady
        speed instead of surging and crawling (the old whole-segment
        smoothstep did exactly that)."""
        def vel(u):
            if u < 0.15:
                return 0.25 + 0.75 * _ss(0.0, 0.15, u)
            if u > 0.85:
                return 1.0 - 0.75 * _ss(0.85, 1.0, u)
            return 1.0
        cum = [0.0]
        for i in range(1, n + 1):
            cum.append(cum[-1] + vel((i - 0.5) / n) / n)
        total = cum[-1]
        return [c * sweep / total for c in cum]

    def _angle(self, s):
        table = self._ang_tables[getattr(self, "_speed_name",
                                         "brisk")]
        pos = min(1.0, max(0.0, s)) * (len(table) - 1)
        i = int(pos)
        if i >= len(table) - 1:
            return table[-1]
        return table[i] + (table[i + 1] - table[i]) * (pos - i)

    # -- camera ----------------------------------------------------
    def _camera(self, s):
        ang = self._angle(s) + 0.35 * s
        r = _keyframe(s, [(0.0, 175), (0.18, 76), (0.82, 76),
                          (1.0, 185)])
        h = _keyframe(s, [(0.0, 72), (0.18, 21), (0.82, 21),
                          (1.0, 84)])
        if 0.18 < s < 0.82:  # the orbit's own life
            r += 5 * math.sin(ang * 2)
            h += 7 * math.sin(ang * 3 + 1.0)
        cam = (r * math.cos(ang), h, r * math.sin(ang))
        look = (8 * math.cos(ang + math.pi / 2), 10,
                8 * math.sin(ang + math.pi / 2))
        roll = 0.16 * math.sin(ang * 2) * (1 if 0.2 < s < 0.8
                                          else 0.3)
        return cam, look, roll

    # -- frame -----------------------------------------------------
    def _label_font(self):
        try:
            return ImageFont.truetype(
                "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
                15)
        except Exception:
            return ImageFont.load_default()

    def draw(self, ctx):
        try:
            seg_s = float(self.config.get("nc_segment_s", 45))
        except (TypeError, ValueError):
            seg_s = 45.0
        seg_s = min(180.0, max(20.0, seg_s))
        speed = self.config.get("nc_speed", "brisk")
        if self._seg_t == 0.0:
            self._speed_name = speed if speed in SPEEDS else "brisk"
            self._sweep = SPEEDS[self._speed_name]
        city = self._cities[self._city_idx % len(self._cities)]
        s = min(1.0, self._seg_t / seg_s)
        img = self._render(city, s)
        fade = 1.5  # seconds of fade at each end of the segment
        bright = min(_ss(0.0, fade, self._seg_t),
                     1.0 - _ss(seg_s - fade, seg_s, self._seg_t))
        if bright < 1.0:
            img = Image.blend(Image.new("RGB", (W, H)), img, bright)
        # City name label: fades in with the flight, holds, and is
        # gone by 5 s so the rest of the segment stays clean.
        la = 1.0
        if self._seg_t < 0.6:
            la = self._seg_t / 0.6
        elif self._seg_t > 4.0:
            la = max(0.0, (5.0 - self._seg_t) / 1.0)
        if la > 0.0:
            if not hasattr(self, "_font"):
                self._font = self._label_font()
            d = ImageDraw.Draw(img)
            d.text((9, H - 24), city["name"].upper(),
                   font=self._font,
                   fill=tuple(int(v * la) for v in (205, 212, 222)))
        self.dot_count = len(city["boxes"])
        self._seg_t += self.tick_s
        if self._seg_t >= seg_s:
            self._seg_t = 0.0
            self._city_idx = (self._city_idx + 1) % len(self._cities)
        return img

    def _render(self, city, s):
        cam, look, roll = self._camera(s)
        img = self._skies[self._city_idx % len(self._cities)].copy()
        d = ImageDraw.Draw(img)
        fx = look[0] - cam[0]
        fy = look[1] - cam[1]
        fz = look[2] - cam[2]
        fl = math.sqrt(fx * fx + fy * fy + fz * fz)
        fx, fy, fz = fx / fl, fy / fl, fz / fl
        rx, ry, rz = -fz, 0.0, fx
        rl = math.sqrt(rx * rx + ry * ry + rz * rz) or 1.0
        rx, ry, rz = rx / rl, ry / rl, rz / rl
        ux, uy, uz = (ry * fz - rz * fy, rz * fx - rx * fz,
                      rx * fy - ry * fx)
        if roll:
            cr, sr = math.cos(roll), math.sin(roll)
            rx, ry, rz, ux, uy, uz = (
                rx * cr + ux * sr, ry * cr + uy * sr,
                rz * cr + uz * sr, ux * cr - rx * sr,
                uy * cr - ry * sr, uz * cr - rz * sr)
        cx, cy, cz = cam
        RW, RH = W * SS, H * SS

        def proj(px, py, pz):
            vx, vy, vz = px - cx, py - cy, pz - cz
            z = vx * fx + vy * fy + vz * fz
            if z < 1.2:
                return None
            return (RW / 2 + FOCAL * (vx * rx + vy * ry + vz * rz) / z,
                    RH / 2 - FOCAL * (vx * ux + vy * uy + vz * uz) / z,
                    z)

        gp = [proj(px, 0, pz) for px, pz in
              ((-90, -90), (90, -90), (90, 90), (-90, 90))]
        if all(gp):
            d.polygon([(p[0], p[1]) for p in gp], fill=(4, 6, 11))
        av = city["spacing"] / 2.0
        for a in (-av, av):
            for p, q in (((a, 0.05, -70), (a, 0.05, 70)),
                         ((-70, 0.05, a), (70, 0.05, a))):
                pa, pb = proj(*p), proj(*q)
                if pa and pb:
                    d.line([pa[:2], pb[:2]], fill=(13, 17, 26))

        outlines = self.config.get("nc_outlines", True)
        # Collect each building's visible faces, then draw building
        # by building, far to near: a building's fills first, then
        # its outlines, then its windows. Drawing every face of
        # every building in one global painter's sort let a
        # neighbour's later fill paint over a foreground building's
        # edge line where the two grazed - the missing vertical
        # line on foreground boxes (Mark's catch, Dec 17).
        buildings = []
        for box in city["boxes"]:
            pc = [proj(*p) for p in box.corners]
            cen = tuple(sum(p[i] for p in box.corners) / 8
                        for i in range(3))
            bdepth = math.sqrt((cen[0] - cx) ** 2 + (cen[1] - cy) ** 2
                               + (cen[2] - cz) ** 2)
            faces = []
            for idxs, kind, wins in box.faces:
                pts3 = [box.corners[i] for i in idxs]
                fcen = tuple(sum(p[i] for p in pts3) / 4
                             for i in range(3))
                ax, ay, az = pts3[1][0] - pts3[0][0], \
                    pts3[1][1] - pts3[0][1], pts3[1][2] - pts3[0][2]
                bx, by, bz = pts3[3][0] - pts3[0][0], \
                    pts3[3][1] - pts3[0][1], pts3[3][2] - pts3[0][2]
                nx, ny, nz = (ay * bz - az * by, az * bx - ax * bz,
                              ax * by - ay * bx)
                # The corner winding makes n the INWARD normal, so
                # a face is visible only when the camera sits on
                # the side n points away from (dot < 0). This test
                # shipped inverted in v1/v2 - every building drew
                # its two far faces and culled the near ones, so
                # the silhouette verticals never got an outline
                # (Mark's missing line, Dec 17). The top face takes
                # the same test: seen from below, it is culled too.
                if nx * (cx - fcen[0]) + ny * (cy - fcen[1]) \
                        + nz * (cz - fcen[2]) >= 0:
                    continue
                pp = [pc[i] for i in idxs]
                if any(p is None for p in pp):
                    continue
                fdepth = math.sqrt((fcen[0] - cx) ** 2
                                   + (fcen[1] - cy) ** 2
                                   + (fcen[2] - cz) ** 2)
                faces.append((fdepth, pp, kind, wins))
            if faces:
                buildings.append((bdepth, faces, box.accent))
        buildings.sort(key=lambda t: -t[0])

        for _bdepth, faces, acc in buildings:
            faces.sort(key=lambda t: -t[0])
            drawn = []
            for _fdepth, pp, kind, wins in faces:
                fog = max(0.0, 1.0 - _fdepth / 430.0)
                base = SHADE[kind] * (0.35 + 0.65 * fog)
                col = tuple(int(base * v) for v in (0.75, 0.9, 1.5))
                tint = tuple(int(col[i] * 0.92 + acc[i] * 0.08)
                             for i in range(3))
                poly = [(p[0], p[1]) for p in pp]
                d.polygon(poly, fill=tint)
                drawn.append((pp, kind, wins, fog))
            if outlines:
                for pp, kind, _wins, fog in drawn:
                    ab = (0.45 + 0.55 * fog) * (1.0 if kind == "top"
                                                else 0.8)
                    poly = [(p[0], p[1]) for p in pp]
                    d.line(poly + [poly[0]],
                           fill=tuple(int(v * ab) for v in acc),
                           width=SS)
            for pp, kind, wins, fog in drawn:
                if kind == "top" or not wins:
                    continue
                (ax_, ay_, _z1), (bx_, by_, _z2), (cx_, cy_, _z3), \
                    (dx_, dy_, _z4) = pp
                dim0 = 0.70 + 0.30 * fog
                for u, v, wcol, phase in wins:
                    flick = 0.85 + 0.15 * math.sin(
                        self._seg_t * 6.7 + phase)
                    dim = dim0 * flick
                    iu, iv = 1 - u, 1 - v
                    x = (ax_ * iu + bx_ * u) * iv \
                        + (dx_ * iu + cx_ * u) * v
                    y = (ay_ * iu + by_ * u) * iv \
                        + (dy_ * iu + cy_ * u) * v
                    if -SS < x < RW + SS and -SS < y < RH + SS:
                        d.rectangle([x, y, x + SS - 1, y + SS - 1],
                                    fill=tuple(int(c * dim)
                                               for c in wcol))

        if self.config.get("nc_traffic", True):
            tick = int(self._seg_t / self.tick_s)
            for k in range(14):
                lane = -av if k % 2 == 0 else av
                along = ((tick * 2 + k * 23) % 150) - 75
                if k % 3:
                    p = (lane + (0.8 if k % 2 == 0 else -0.8), 0.4,
                         along)
                else:
                    p = (along, 0.4, lane + 0.8)
                sp = proj(*p)
                if sp:
                    d.rectangle([sp[0], sp[1], sp[0] + SS - 1,
                                 sp[1] + SS - 1],
                                fill=(235, 240, 255) if k % 2 == 0
                                else (255, 70, 60))
        return img.resize((W, H), Image.BILINEAR)

    def admin_fields(self):
        return [
            {"key": "nc_segment_s", "label": "Seconds per city",
             "type": "number"},
            {"key": "nc_speed", "label": "Flight speed",
             "type": "select",
             "options": ["relaxed", "brisk", "frantic"]},
            {"key": "nc_outlines", "label": "Neon building outlines",
             "type": "checkbox"},
            {"key": "nc_traffic", "label": "Street traffic",
             "type": "checkbox"},
        ]
