"""Module 14: Tail Watch.

Follow specific aeroplanes - yours, your friends', any tail you
care about - on the free community ADS-B feed at adsb.lol, the
same source Skywatch drinks from. No account, no FlightAware
alerts subscription: the feed is queried by registration, one
call per watched tail every poll, and a tail counts as departed
when the feed first catches it airborne.

The admin page holds up to twelve tail numbers. When one or more
are airborne, the wall shows a map of the aeroplane -
state and country outlines from the same Natural Earth data as
the weather map, its breadcrumb trail behind it, a range ring
sized to the view for scale, and a strip with altitude, speed,
heading and the distance and bearing from home. The view's
scale is the admin page's choice: a fixed height, or automatic,
which frames the aeroplane and home together - a local flight
gets a local map. With several airborne, the view
cycles between them. When none are airborne, a quiet board lists
every watched tail with when it was last seen.

Positions glide between polls on each aircraft's reported track
and groundspeed, the Skywatch convention, and a position the
feed has not refreshed ages out rather than posing as live.
"""
import json
import math
import os
import time
import urllib.request

from PIL import Image, ImageDraw

from ledwall.core.geo import Projection
from ledwall.core.render import _rings
from ledwall.modules.base import Module
from ledwall.modules.skywatch import (BANDS, TYPE_NAMES, _advance,
                                      _band_color, _bearing_dist,
                                      _compass, _font, _get_json)

W, H = 256, 192
HEADER_H = 16
STRIP_H = 27
MAP_H = H - HEADER_H - STRIP_H
FEED = "https://api.adsb.lol/v2/reg/{reg}"
MAX_TAILS = 12
AUTO_MIN_NM = 40.0     # the automatic view is never tighter
AUTO_MAX_NM = 900.0    # ... and never wider
STALE_S = 600          # a position older than this is history

FONT_S = _font(9)
FONT_M = _font(11)
FONT_L = _font(13)
LABEL = (120, 140, 160)
VALUE = (225, 232, 240)
LAND = (9, 15, 23)
COAST = (40, 60, 82)
STATE = (28, 44, 62)
HOME_C = (255, 176, 0)
TRAIL_C = (104, 116, 130)   # muted blue-grey, deliberately
# outside the altitude band palette: the trail is history,
# the aeroplane's own colour is its altitude - the two must
# never be confusable

_DATA = os.path.join(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))), "data")
_OUTLINES = None


def _outlines():
    """Country fills and US state lines, loaded once: the same
    Natural Earth files the weather map draws from."""
    global _OUTLINES
    if _OUTLINES is None:
        _OUTLINES = []
        for fn, kind in (("world-countries.json", "land"),
                         ("us-states.json", "state")):
            try:
                with open(os.path.join(_DATA, fn)) as fh:
                    geo = json.load(fh)
                rings = []
                for feat in geo["features"]:
                    rings.extend(_rings(feat["geometry"]))
                _OUTLINES.append((kind, rings))
            except Exception:
                pass  # a missing file costs detail, not the map
    return _OUTLINES


def _tails(config):
    out = []
    for t in config.get("tw_tails") or []:
        t = "".join(ch for ch in str(t).upper() if ch.isalnum())
        if t and t not in out:
            out.append(t)
    return out[:MAX_TAILS]


def _ago(ts, now):
    s = max(0, int(now - ts))
    if s < 90:
        return "%dS AGO" % s
    if s < 5400:
        return "%d MIN AGO" % (s // 60)
    if s < 172800:
        return "%dH %02dM AGO" % (s // 3600, (s % 3600) // 60)
    return "%d DAYS AGO" % (s // 86400)


class TailwatchModule(Module):
    name = "tailwatch"
    title = "Tail Watch"
    tick_s = 1.0
    fetch_s = 30
    PERSIST = ("watch", "_polled_ok")

    def setup(self, config):
        super().setup(config)
        self.watch = {}      # reg -> state dict (see _blank)
        self.dot_count = 0
        self._polled_ok = False
        self._base = None    # cached outline map for the viewport
        self._base_key = None

    def _blank(self, reg):
        return {"reg": reg, "hex": "", "lat": None, "lon": None,
                "alt": None, "ground": False, "gs": None,
                "track": None, "call": "", "type": "",
                "pos_at": 0.0, "seen_at": 0.0, "air_at": 0.0,
                "trail": []}

    # -- data ------------------------------------------------------
    def refresh_data(self):
        tails = _tails(self.config)
        now = time.time()
        for reg in list(self.watch):
            if reg not in tails:
                del self.watch[reg]
        ok = False
        for reg in tails:
            st = self.watch.setdefault(reg, self._blank(reg))
            try:
                data = _get_json(FEED.format(reg=reg), timeout=6)
            except Exception:
                continue  # keep the last picture; never raise
            ok = True
            ac = None
            for a in data.get("ac", []):
                if a.get("lat") is not None and \
                        a.get("lon") is not None:
                    ac = a
                    break
            if ac is None:
                continue
            alt = ac.get("alt_baro")
            ground = not isinstance(alt, (int, float))
            if ground:
                alt = None
            seen_pos = ac.get("seen_pos")
            pos_at = now - seen_pos if isinstance(
                seen_pos, (int, float)) else now
            was_air = st["alt"] is not None
            is_air = alt is not None
            st.update({
                "hex": ac.get("hex", ""), "lat": ac["lat"],
                "lon": ac["lon"], "alt": alt, "ground": ground,
                "gs": ac.get("gs"), "track": ac.get("track"),
                "call": (ac.get("flight") or "").strip(),
                "type": ac.get("t") or "",
                "pos_at": pos_at, "seen_at": now,
            })
            if is_air:
                if not was_air:
                    st["trail"] = []  # a new flight, a new trail
                    st["air_at"] = now
                last = st["trail"][-1] if st["trail"] else None
                if last is None or _bearing_dist(
                        last[0], last[1], ac["lat"], ac["lon"])[0] \
                        >= 0.15:
                    st["trail"].append((ac["lat"], ac["lon"]))
                    del st["trail"][:-300]
        self._polled_ok = ok
        self.dot_count = sum(
            1 for st in self.watch.values() if st["alt"] is not None)

    # -- helpers ---------------------------------------------------
    def _home(self):
        try:
            return (float(self.config.get("sw_lat", 35.1404)),
                    float(self.config.get("sw_lon", -111.6694)),
                    (self.config.get("sw_label") or "KFLG")[:6]
                    .upper())
        except (TypeError, ValueError):
            return 35.1404, -111.6694, "KFLG"

    def _live_pos(self, st, now):
        """The plotted position: the last fix, dead-reckoned along
        the reported track for up to 90 seconds, and nothing at
        all once the fix is older than STALE_S."""
        if st["lat"] is None or not st["pos_at"]:
            return None
        age = now - st["pos_at"]
        if age > STALE_S:
            return None
        lat, lon = st["lat"], st["lon"]
        if st["alt"] is not None and st["gs"] and \
                st["track"] is not None and age > 5:
            lat, lon = _advance(lat, lon, st["track"], st["gs"],
                                min(age, 90))
        return lat, lon, age

    def _airborne(self, now):
        out = []
        for reg in _tails(self.config):
            st = self.watch.get(reg)
            if st and st["alt"] is not None and \
                    self._live_pos(st, now):
                out.append(st)
        return out

    def _view(self, lat, lon):
        """Where the live map looks, and how tall it is in nm.
        The admin page picks a fixed height, or 0 for automatic:
        centre between the aeroplane and home, tall enough to
        hold both with margin. A fixed view stays centred on
        the aeroplane, as it always has."""
        try:
            want = float(self.config.get("tw_span_nm", 0))
        except (TypeError, ValueError):
            want = 0.0
        if want > 0:
            return lat, lon, min(1200.0, max(20.0, want))
        hlat, hlon, _ = self._home()
        dist, _ = _bearing_dist(hlat, hlon, lat, lon)
        span = min(AUTO_MAX_NM, max(AUTO_MIN_NM, dist * 1.4))
        return (lat + hlat) / 2.0, (lon + hlon) / 2.0, span

    def _base_map(self, clat, clon, span_nm):
        """The outline map for a viewport, cached per rounded
        centre and span step: countries filled, state lines
        over them, and a range ring in the middle for scale -
        the largest round size that sits comfortably inside
        the view, so the ring stays honest at any scale."""
        key = (round(clat, 1), round(clon, 1), round(span_nm / 5))
        if self._base is not None and self._base_key == key:
            return self._base, self._base_proj
        lat_span = span_nm / 60.0
        lon_span = lat_span * (W / MAP_H) / max(
            0.2, math.cos(math.radians(clat)))
        proj = Projection((clon - lon_span / 2, clat - lat_span / 2,
                           clon + lon_span / 2, clat + lat_span / 2),
                          width=W, height=MAP_H)
        img = Image.new("RGB", (W, MAP_H), (2, 6, 12))
        d = ImageDraw.Draw(img)
        for kind, rings in _outlines():
            for ring in rings:
                pts = [proj.xy(lon, lat) for lon, lat in ring]
                if len(pts) < 3:
                    continue
                xs = [p[0] for p in pts]
                ys = [p[1] for p in pts]
                if max(xs) < 0 or min(xs) > W or \
                        max(ys) < 0 or min(ys) > MAP_H:
                    continue
                if kind == "land":
                    d.polygon(pts, fill=LAND, outline=COAST)
                else:
                    d.line(pts + [pts[0]], fill=STATE)
        cx, cy = proj.xy(clon, clat)
        ring_nm = 5
        for cand in (5, 10, 25, 50, 100, 200, 400):
            if cand * 3 <= span_nm:
                ring_nm = cand
        _, ry = proj.xy(clon, clat + ring_nm / 60.0)
        r = abs(cy - ry)
        d.ellipse([cx - r, cy - r, cx + r, cy + r],
                  outline=(24, 42, 58))
        d.text((cx + 3, cy - r - 4), "%d NM" % ring_nm,
               font=FONT_S, fill=(70, 100, 120))
        self._base, self._base_key, self._base_proj = img, key, proj
        return img, proj

    # -- drawing ---------------------------------------------------
    def draw(self, ctx):
        now = time.time()
        tails = _tails(self.config)
        air = self._airborne(now)
        img = Image.new("RGB", (W, H), (2, 6, 12))
        d = ImageDraw.Draw(img)
        if not tails:
            d.text((6, 4), "TAIL WATCH", font=FONT_M,
                   fill=(205, 214, 224))
            d.text((6, 40), "NO TAILS WATCHED", font=FONT_M,
                   fill=LABEL)
            d.text((6, 58), "ADD UP TO 12 IN THE ADMIN PAGE",
                   font=FONT_S, fill=LABEL)
            return img
        if air:
            self._draw_live(img, d, air, now)
        else:
            self._draw_quiet(img, d, tails, now)
        return img

    def _draw_live(self, img, d, air, now):
        try:
            cycle = int(self.config.get("tw_cycle_s", 15))
        except (TypeError, ValueError):
            cycle = 15
        cycle = min(120, max(5, cycle))
        focus = air[int(now // cycle) % len(air)]
        lat, lon, age = self._live_pos(focus, now)
        hlat, hlon, hlabel = self._home()
        clat, clon, span_nm = self._view(lat, lon)
        base, proj = self._base_map(clat, clon, span_nm)
        img.paste(base, (0, HEADER_H))
        dm = ImageDraw.Draw(img)
        # home marker, when the view happens to include it
        hx, hy = proj.xy(hlon, hlat)
        if 0 <= hx < W and 0 <= hy < MAP_H:
            hy += HEADER_H
            dm.polygon([(hx, hy - 4), (hx + 4, hy), (hx, hy + 4),
                        (hx - 4, hy)], outline=HOME_C)
            dm.text((hx + 6, hy - 5), hlabel, font=FONT_S,
                    fill=HOME_C)
        show_trail = self.config.get("tw_trail", True)
        for st in air:
            pos = self._live_pos(st, now)
            if not pos:
                continue
            la, lo, _ = pos
            x, y = proj.xy(lo, la)
            if not (-8 <= x < W + 8 and -8 <= y < MAP_H + 8):
                continue
            y += HEADER_H
            color = _band_color(st["alt"])
            if st is focus:
                if show_trail:
                    pts = [proj.xy(tlo, tla)
                           for tla, tlo in st["trail"]]
                    pts = [(px, py + HEADER_H) for px, py in pts]
                    pts.append((x, y))
                    n = len(pts)
                    for i in range(n - 1):
                        f = (i + 1) / n
                        c = tuple(int(v * (0.25 + 0.75 * f))
                                  for v in TRAIL_C)
                        dm.line([pts[i], pts[i + 1]], fill=c,
                                width=1)
                if st["track"] is not None and st["gs"] and \
                        st["gs"] > 20:
                    # a ten-minute trend line: at this map's scale
                    # the one-minute vector Skywatch draws would
                    # be a single pixel at GA speeds
                    ln = min(34.0, st["gs"] / 6.0 / span_nm * MAP_H)
                    rad = math.radians(st["track"])
                    dm.line([(x, y), (x + ln * math.sin(rad),
                                      y - ln * math.cos(rad))],
                            fill=color)
                pulse = 5 if int(now * 2) % 2 == 0 else 4
                dm.ellipse([x - pulse, y - pulse, x + pulse,
                            y + pulse], outline=color, width=2)
                dm.ellipse([x - 1, y - 1, x + 1, y + 1],
                           fill=(255, 255, 255))
            else:
                dm.ellipse([x - 2, y - 2, x + 2, y + 2], fill=color)
                dm.text((x + 5, y - 5), st["reg"], font=FONT_S,
                        fill=color)
        # header
        dm.text((6, 3), "TAIL WATCH", font=FONT_M,
                fill=(205, 214, 224))
        head = focus["reg"]
        if len(air) > 1:
            head += "  %d/%d" % (air.index(focus) + 1, len(air))
        tw = dm.textlength(head, font=FONT_L)
        dm.text((W - 6 - tw, 2), head, font=FONT_L,
                fill=_band_color(focus["alt"]))
        # strip: numbers on the first line, story on the second
        sy = H - STRIP_H + 3
        dm.line([(0, H - STRIP_H), (W, H - STRIP_H)],
                fill=(34, 54, 72))
        bits = []
        if focus["alt"] is not None:
            bits.append("ALT %s FT" % format(
                int(focus["alt"]), ","))
        if focus["gs"]:
            bits.append("SPD %d KT" % focus["gs"])
        if focus["track"] is not None:
            bits.append("HDG %03d" % focus["track"])
        dm.text((6, sy), "  ".join(bits), font=FONT_M, fill=VALUE)
        dist, brg = _bearing_dist(hlat, hlon, lat, lon)
        story = "%d NM %s OF %s" % (round(dist), _compass(brg),
                                    hlabel)
        tname = TYPE_NAMES.get(focus["type"])
        if tname:
            story += "  ·  " + tname.upper()
        elif focus["type"]:
            story += "  ·  " + focus["type"]
        if age > 45:
            story += "  ·  POS " + _ago(now - age, now)
        dm.text((6, sy + 14), story, font=FONT_S, fill=LABEL)

    def _draw_quiet(self, img, d, tails, now):
        d.text((6, 3), "TAIL WATCH", font=FONT_M,
                fill=(205, 214, 224))
        right = "NONE AIRBORNE"
        tw = d.textlength(right, font=FONT_M)
        d.text((W - 6 - tw, 3), right, font=FONT_M, fill=LABEL)
        d.line([(0, HEADER_H), (W, HEADER_H)], fill=(34, 54, 72))
        rows = []
        for reg in tails:
            st = self.watch.get(reg)
            if st is None or not st["seen_at"]:
                rows.append((reg, "NOT SEEN YET", LABEL))
            elif st["ground"] and now - st["seen_at"] < 900:
                rows.append((reg, "ON THE GROUND NOW",
                             (0, 210, 200)))
            elif st["seen_at"]:
                rows.append((reg, "LAST SEEN " + _ago(
                    st["seen_at"], now), LABEL))
        cols = 2 if len(rows) > 6 else 1
        per = (len(rows) + cols - 1) // cols
        col_w = W // cols
        for i, (reg, status, color) in enumerate(rows):
            x = 6 + (i // per) * col_w
            y = HEADER_H + 7 + (i % per) * 25
            d.text((x, y), reg, font=FONT_M, fill=VALUE)
            d.text((x, y + 13), status, font=FONT_S, fill=color)
        if not self._polled_ok:
            d.text((6, H - 13), "FEED NOT REACHED YET", font=FONT_S,
                   fill=(255, 176, 0))

    def admin_fields(self):
        return [
            {"key": "tw_tails", "label": "Watched tail numbers",
             "type": "text"},
            {"key": "tw_cycle_s",
             "label": "Seconds per aircraft (several airborne)",
             "type": "number"},
            {"key": "tw_span_nm",
             "label": "Map height in nm (0 = automatic)",
             "type": "number"},
            {"key": "tw_trail", "label": "Breadcrumb trail",
             "type": "checkbox"},
        ]
