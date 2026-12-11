"""Rocket Launch Board: launches near Flagstaff, counted down.

Data is Launch Library 2 (The Space Devs, free, no key): the
next fifty scheduled launches worldwide, fetched whole and
then filtered HERE, on the wall, to the pads a launch can
actually be seen from - within 1,100 miles of home. In
practice that is Vandenberg (509 mi, due west) and, as a
long shot, Starbase, Texas (1,069 mi, ESE, horizon-grazing).
Everything else on Earth is below our horizon at any altitude
a launcher reaches, so it never makes the board.

Each near launch with a firm time is tagged by the sun's
height at home a few minutes after liftoff (the wall's own
astro math, the same the Day & Night module uses):

  VISIBLE           sun just set to 12 degrees down - we are
                    dark, the plume is still sunlit. The
                    jellyfish window; these are the ones
                    worth going outside for.
  POSSIBLY VISIBLE  fully dark - no sunlit plume, but a
                    second-stage burn can still show as a
                    moving light.
  (no label)        lit sky - at 500 miles the plume washes
                    out, so daylight launches carry no tag.

When the next launch carries a label, the header gives the
looking directions instead of the map: compass point, how
high it rides (from the pad's distance and the altitude a
launcher reaches), and the local clock window to watch. It
is a geometry forecast, not a promise - cloud, haze and the
exact trajectory still decide any given night.

NET precision is honored as before: a launch only dated to
the day or month shows NET <date> and carries no visibility
tag, because the hour is the whole question.

The free API throttles hard (15 requests/hour per address),
so the cadence is a polite 30 minutes once data is flowing,
and a failed fetch always keeps the last good list.
"""
import calendar
import json
import math
import time
import urllib.request
from datetime import datetime

from PIL import Image, ImageDraw

from ledwall.core import astro, render
from ledwall.core.geo import CANVAS_H, CANVAS_W, Projection
from ledwall.core.regions import get_region
from ledwall.modules.base import Module
from ledwall.modules.skywatch import _font

API = ("https://ll.thespacedevs.com/2.2.0/launch/upcoming/"
       "?limit=50")
ACCENT = (255, 169, 77)
LABEL = (140, 140, 150)
VALUE = (240, 240, 245)
DIM = (110, 112, 125)
BG = (7, 8, 14)
DONE = ("Success", "Failure", "Partial Failure")
STATUS_C = {"Go": (0, 220, 120), "TBD": (255, 190, 0),
            "TBC": (255, 190, 0), "Hold": (255, 92, 40),
            "In Flight": (80, 200, 255)}
MON = ("JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG",
       "SEP", "OCT", "NOV", "DEC")
DOW = ("MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN")

# --- the near-Flagstaff geometry --------------------------------
EARTH_R = 6371.0
RANGE_KM = 1770.0        # ~1,100 mi: Vandenberg + Starbase
RANGE_MI = 1100
LONG_SHOT_KM = 1200.0    # past this a launch only grazes us
COMPASS = ("N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE",
           "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW")
TIER_C = {"TWILIGHT": (255, 200, 90), "NIGHT": (130, 170, 255),
          "DAY": DIM}
# what the board calls each tier - daylight launches get no
# label: at 500 miles the plume washes out against a lit sky
TIER_LABEL = {"TWILIGHT": "VISIBLE",
              "NIGHT": "POSSIBLY VISIBLE"}
HOME_C = (120, 220, 255)


def _dist_bearing(lat1, lon1, lat2, lon2):
    """Great-circle distance (km) and initial bearing (deg)
    from point 1 to point 2."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = (math.sin(dp / 2) ** 2
         + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2)
    dist = 2 * EARTH_R * math.asin(math.sqrt(a))
    y = math.sin(dl) * math.cos(p2)
    x = (math.cos(p1) * math.sin(p2)
         - math.sin(p1) * math.cos(p2) * math.cos(dl))
    return dist, (math.degrees(math.atan2(y, x)) + 360) % 360


def _tier(net, precise, hlat, hlon):
    """Visibility class from the sun's altitude at home a few
    minutes after liftoff, when the vehicle is up. None when
    the time is not firm enough for the question to mean
    anything (day-or-looser precision)."""
    if not precise:
        return None
    alt, _ = astro.sun_altaz(net + 240, hlat, hlon)
    if alt > 0:
        return "DAY"
    if alt >= -12:
        return "TWILIGHT"
    return "NIGHT"


def _guidance(l):
    """Where and when to look for a possibly-visible launch:
    a ladder of (font size, line) candidates, most informative
    first - the caller draws the first that fits. The height
    a launcher reaches is assumed 150 km for a near pad,
    260 km for a long shot (only an upper stage at full
    height can graze us from that far)."""
    dist, brg = l["dist"], l["bearing"]
    compass = COMPASS[int((brg + 11.25) // 22.5) % 16]
    far = dist > LONG_SHOT_KM
    href = 260.0 if far else 150.0
    dip = dist * dist / (2 * EARTH_R)
    top = (math.degrees(math.atan((href - dip) / dist))
           if href > dip else 0.0)
    if top <= 1.0:
        elev, elev_s = "JUST ABOVE THE HORIZON", "ON THE HORIZON"
    elif top < 2.5:
        elev = elev_s = "VERY LOW"
    else:
        elev = "LOW, UP TO ~%d DEG" % round(top)
        elev_s = "MAX ~%d DEG UP" % round(top)
    w0, w1 = (5, 12) if far else (2, 8)
    t0 = time.localtime(l["net"] + w0 * 60)
    t1 = time.localtime(l["net"] + w1 * 60)
    win = "%02d:%02d-%02d:%02d" % (t0.tm_hour, t0.tm_min,
                                   t1.tm_hour, t1.tm_min)
    look = "LOOK " + compass
    motion = ""
    if l["lon"] <= -115:
        motion = "HEADS SOUTH"
    elif l["lon"] >= -100:
        motion = "MOVES EAST"
    full = " · ".join([look, elev, "BEST " + win]
                      + ([motion] if motion else []))
    mid = " · ".join([look, elev, win])
    short = " · ".join([look, elev_s, win])
    return [(10, full), (10, mid), (9, mid), (9, short)]


def _parse_net(text):
    """LL2's ISO timestamps ('...Z', sometimes with an offset)
    to epoch seconds; None when unparseable."""
    if not text:
        return None
    try:
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
        return dt.timestamp()
    except ValueError:
        pass
    for fmt in ("%Y-%m-%dT%H:%M:%SZ", "%Y-%m-%dT%H:%M:%S"):
        try:
            return calendar.timegm(time.strptime(text, fmt))
        except ValueError:
            continue
    return None


def _parse(data, now):
    """LL2 payload -> launch dicts, soonest first. Entries that
    already flew (the feed keeps them briefly) and stale NETs
    are dropped."""
    out = []
    for r in data.get("results", []):
        status = (r.get("status") or {}).get("abbrev") or ""
        if status in DONE:
            continue
        net = _parse_net(r.get("net"))
        if net is None or net < now - 3600:
            continue
        name = r.get("name") or ""
        vehicle = ((r.get("rocket") or {}).get(
            "configuration") or {}).get("name") or ""
        mission = (r.get("mission") or {}).get("name") or ""
        if not mission and "|" in name:
            mission = name.split("|", 1)[1].strip()
        if not vehicle and "|" in name:
            vehicle = name.split("|", 1)[0].strip()
        pad = r.get("pad") or {}
        loc = (pad.get("location") or {}).get("name") or ""
        try:
            lat = float(pad.get("latitude"))
            lon = float(pad.get("longitude"))
        except (TypeError, ValueError):
            lat = lon = None
        prec = ((r.get("net_precision") or {}).get("name")
                or "Hour")
        out.append({
            "net": net, "vehicle": vehicle, "mission": mission,
            "provider": (r.get("launch_service_provider")
                         or {}).get("name") or "",
            "pad": pad.get("name") or "", "loc": loc,
            "lat": lat, "lon": lon, "status": status,
            "precise": prec in ("Second", "Minute", "Hour"),
            "precision": prec})
    out.sort(key=lambda l: l["net"])
    return out


def _fit(d, text, font, maxw):
    while text and d.textlength(text, font) > maxw:
        text = text[:-1]
    return text


def _countdown(net, now):
    s = int(net - now)
    if s < 0:
        return "T+" + _hms(-s)
    return _hms(s)


def _hms(s):
    d, s = divmod(s, 86400)
    h, s = divmod(s, 3600)
    m, s = divmod(s, 60)
    if d:
        return "%dD %02d:%02d:%02d" % (d, h, m, s)
    return "%02d:%02d:%02d" % (h, m, s)


def _date_label(net):
    lt = time.localtime(net)
    return "%s %s %02d" % (DOW[lt.tm_wday], MON[lt.tm_mon - 1],
                           lt.tm_mday)


class LaunchesModule(Module):
    name = "launches"
    title = "Rocket Launch Board"
    tick_s = 1  # the countdown ticks every second
    PERSIST = ("launches", "fetched")

    @property
    def fetch_s(self):
        # 30 minutes once data is flowing (the free API allows
        # 15 requests an hour; two is plenty). Until the first
        # list lands, retry every two minutes - brisk, but not
        # hammering a throttled API (see the ISS module's note).
        return 1800 if self.launches else 120

    def setup(self, config):
        self.cfg = config
        self.proj = Projection(get_region("CONUS")["bbox"])
        self.launches = []
        self.fetched = 0.0
        self.dot_count = 0

    def _home(self):
        """Home for the sky modules: the Sky Watch center,
        KFLG by default (same pattern as Tail Watch)."""
        try:
            return (float(self.cfg.get("sw_lat", 35.1404)),
                    float(self.cfg.get("sw_lon", -111.6694)))
        except (TypeError, ValueError):
            return 35.1404, -111.6694

    def _near(self):
        """The worldwide list, filtered to pads within range
        of home and enriched with distance, bearing, site and
        visibility tier - all derived fresh each draw, so the
        persisted list keeps its old shape."""
        hlat, hlon = self._home()
        out = []
        for l in self.launches:
            if l["lat"] is None:
                continue
            dist, brg = _dist_bearing(hlat, hlon,
                                      l["lat"], l["lon"])
            if dist > RANGE_KM:
                continue
            e = dict(l)
            e["dist"] = dist
            e["bearing"] = brg
            e["tier"] = _tier(l["net"], l["precise"],
                              hlat, hlon)
            site = (l["loc"].split(",")[0] or l["pad"]).upper()
            e["site"] = site
            out.append(e)
        return out

    def refresh_data(self):
        try:
            req = urllib.request.Request(API, headers={
                "User-Agent": "ledwall (personal LED display)"})
            with urllib.request.urlopen(req, timeout=30) as resp:
                data = json.loads(resp.read().decode("utf-8",
                                                     "replace"))
            parsed = _parse(data, time.time())
            if parsed:
                self.launches = parsed
                self.fetched = time.time()
                self.dot_count = len(parsed)
        except Exception:
            pass  # throttled or down: keep the last good list

    def _thumb(self, tick, near):
        """CONUS, thumbnail-sized, with home marked, the
        near pads dotted and the next pad ringed (the ring
        breathes with the tick)."""
        tw, th = 74, 54
        base = render.build_base(get_region("CONUS"))
        img = base.resize((tw, th)).convert("RGBA")
        black = Image.new("RGBA", (tw, th), (0, 0, 0, 255))
        img = Image.blend(img, black, 0.25)
        d = ImageDraw.Draw(img)
        hlat, hlon = self._home()

        def xy(lat, lon):
            x, y = self.proj.xy(lon, lat)
            return x * tw / CANVAS_W, y * th / CANVAS_H

        hx, hy = xy(hlat, hlon)
        for i, l in enumerate(near):
            tx, ty = xy(l["lat"], l["lon"])
            if i == 0:
                r = 3 + (tick % 3)
                d.ellipse((tx - r, ty - r, tx + r, ty + r),
                          outline=(255, 170, 60, 255))
                d.ellipse((tx - 1, ty - 1, tx + 1, ty + 1),
                          fill=(255, 200, 90, 255))
            else:
                d.ellipse((tx - 1, ty - 1, tx + 1, ty + 1),
                          fill=(200, 170, 120, 200))
        d.line((hx - 2, hy, hx + 2, hy), fill=HOME_C + (255,))
        d.line((hx, hy - 2, hx, hy + 2), fill=HOME_C + (255,))
        return img

    def draw(self, ctx):
        img = Image.new("RGB", (CANVAS_W, CANVAS_H), BG)
        d = ImageDraw.Draw(img)
        now = time.time()
        f_lab = _font(9)
        f_big = _font(25)
        f_mid = _font(11)
        f_row = _font(10)
        f_s = _font(9)

        if not self.launches:
            d.text((5, 4), "ROCKET LAUNCHES", font=_font(11),
                   fill=ACCENT)
            msg = "WAITING FOR LAUNCH DATA"
            d.text(((CANVAS_W - d.textlength(msg, font=f_mid)) / 2,
                    84), msg, font=f_mid, fill=VALUE)
            return img

        near = self._near()
        self.dot_count = len(near)
        show_map = self.cfg.get("launch_sites", True)

        if not near:
            hw = 172 if show_map else CANVAS_W - 10
            d.text((5, 4), _fit(d, "LAUNCHES NEAR FLAGSTAFF",
                                _font(11), hw),
                   font=_font(11), fill=ACCENT)
            if show_map:
                img.paste(self._thumb(ctx, near), (178, 6))
            msg = "NONE SCHEDULED WITHIN %d MI" % RANGE_MI
            d.text(((CANVAS_W - d.textlength(msg, font=f_mid)) / 2,
                    80), msg, font=f_mid, fill=VALUE)
            msg2 = "THE NEAR PADS ARE QUIET RIGHT NOW"
            d.text(((CANVAS_W - d.textlength(msg2, font=f_s)) / 2,
                    100), msg2, font=f_s, fill=LABEL)
            foot = "%d WORLDWIDE TRACKED" % len(self.launches)
            if self.fetched:
                ft = time.localtime(self.fetched)
                foot += " · UPDATED %02d:%02d" % (ft.tm_hour,
                                                  ft.tm_min)
            d.text((5, CANVAS_H - 11),
                   _fit(d, foot, _font(8), CANVAS_W - 10),
                   font=_font(8), fill=DIM)
            return img

        nxt = near[0]
        guide = None
        if nxt["tier"] in ("TWILIGHT", "NIGHT"):
            guide = _guidance(nxt)
        # a visible hero trades the map for room to say where
        # to look; every other hero keeps it
        if guide:
            show_map = False
        text_w = 172 if show_map else CANVAS_W - 10

        head_lab = "NEXT LAUNCH"
        if guide:
            head_lab += " · " + TIER_LABEL[nxt["tier"]]
        d.text((5, 4), _fit(d, head_lab, f_lab, text_w),
               font=f_lab, fill=ACCENT)
        if nxt["precise"]:
            big = _countdown(nxt["net"], now)
            if nxt["net"] >= now:
                big = "T-" + big
        elif nxt["precision"] == "Day":
            big = "NET " + _date_label(nxt["net"]).split(" ", 1)[1]
        else:
            lt = time.localtime(nxt["net"])
            big = "NET %s %d" % (MON[lt.tm_mon - 1], lt.tm_year)
        while d.textlength(big, font=f_big) > text_w and \
                f_big.size > 13:
            f_big = _font(f_big.size - 2)
        d.text((5, 15), big, font=f_big, fill=VALUE)

        head = nxt["vehicle"].upper()
        if nxt["mission"]:
            head += "  ·  " + nxt["mission"].upper()
        if self.cfg.get("launch_provider", True) and \
                nxt["provider"]:
            with_prov = nxt["provider"].upper() + "  ·  " + head
            if d.textlength(with_prov, font=f_mid) <= text_w:
                head = with_prov  # provider only when it fits
        d.text((5, 45), _fit(d, head, f_mid, text_w), font=f_mid,
               fill=VALUE)
        lt = time.localtime(nxt["net"])
        when = "%s %02d:%02d" % (_date_label(nxt["net"]),
                                 lt.tm_hour, lt.tm_min)
        if not nxt["precise"]:
            when = "%s — DATE ONLY, NO SET TIME" % \
                _date_label(nxt["net"])
        sub = when
        place = nxt["pad"] or nxt["loc"]
        if place:
            sub += "  ·  " + place.upper()
        st = nxt["status"].upper()
        stw = d.textlength(st, font=f_s) + 8 if st else 0
        sub = _fit(d, sub, f_s, text_w - stw)
        d.text((5, 59), sub, font=f_s, fill=LABEL)
        if st:
            d.text((5 + d.textlength(sub, font=f_s) + 8, 59), st,
                   font=f_s,
                   fill=STATUS_C.get(nxt["status"], LABEL))
        if show_map:
            img.paste(self._thumb(ctx, near), (178, 6))

        if guide:
            size, line = guide[-1]
            for cand_s, cand in guide:
                if d.textlength(cand, font=_font(cand_s)) \
                        <= text_w:
                    size, line = cand_s, cand
                    break
            d.text((5, 71), _fit(d, line, _font(size), text_w),
                   font=_font(size), fill=TIER_C[nxt["tier"]])
            d.line((4, 86, CANVAS_W - 4, 86), fill=(52, 54, 68))
            y = 92
            step = 19
        else:
            d.line((4, 74, CANVAS_W - 4, 74), fill=(52, 54, 68))
            y = 80
            step = 20

        # the body column starts past the widest possible stamp
        body_x = 5 + d.textlength("WED NOV 30 14:03", font=f_s) + 8
        for l in near[1:6]:
            lt = time.localtime(l["net"])
            stamp = "%s %02d:%02d" % (_date_label(l["net"]),
                                      lt.tm_hour, lt.tm_min)
            d.text((5, y), stamp, font=f_s, fill=DIM)
            body = l["vehicle"].upper()
            if l["site"]:
                body += " · " + l["site"]
            if l["mission"]:
                body += " · " + l["mission"].upper()
            if l["status"] in ("Hold", "In Flight"):
                tag = l["status"].upper()
                tag_c = STATUS_C[l["status"]]
            elif l["tier"] in TIER_LABEL:
                tag = TIER_LABEL[l["tier"]]
                tag_c = TIER_C[l["tier"]]
            elif l["status"]:
                tag = l["status"].upper()
                tag_c = STATUS_C.get(l["status"], LABEL)
            else:
                tag, tag_c = "", LABEL
            stw = d.textlength(tag, font=f_s) if tag else 0
            avail = CANVAS_W - 5 - body_x - (stw + 8 if tag else 0)
            d.text((body_x, y), _fit(d, body, f_row, avail),
                   font=f_row, fill=VALUE)
            if tag:
                d.text((CANVAS_W - 5 - stw, y), tag,
                       font=f_s, fill=tag_c)
            y += step
            if y > CANVAS_H - 24:
                break

        foot = "%d NEARBY · LAUNCH LIBRARY 2" % len(near)
        if self.fetched:
            ft = time.localtime(self.fetched)
            foot += " · UPDATED %02d:%02d" % (ft.tm_hour, ft.tm_min)
        d.text((5, CANVAS_H - 11),
               _fit(d, foot, _font(8), CANVAS_W - 10),
               font=_font(8), fill=DIM)
        return img
