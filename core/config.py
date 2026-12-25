"""Runtime configuration, kept OUTSIDE git's reach.

config.json lives beside the code but is listed in .gitignore, so a
git pull can never clobber the owner's settings (the ledmap v1 data.txt
lesson, and the LS Lite skip-worktree pattern, applied by design).
"""
import json
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFIG_PATH = os.path.join(ROOT, "config.json")

DEFAULTS = {
    "module": "metar_map",
    "region": "CONUS",
    "rotate_regions": [],
    "rotate_s": 120,
    "rotate_modules": [],
    "module_rotate_on": False,
    "module_rotate_s": 120,
    "home_airport": "KFLG",
    "dot_size": 2,
    "show_label": True,
    "show_clock": True,
    "show_icons": True,
    "icon_ts": True,
    "icon_sn": True,
    "icon_ra": True,
    "icon_fg": True,
    "icon_gr": True,
    "icon_anim": "fade",
    "brightness": 60,
    "refresh_s": 300,
    "splash_hold_s": 10,
    "night_mode": False,
    "night_brightness": 25,
    "night_start": "22:00",
    "night_end": "06:00",
    "aq_fish": "lively",
    "aq_turtle_s": 90,
    "aq_rays": True,
    "sw_range_nm": 50,
    "sw_refresh_s": 30,
    "sw_lat": 35.1404,
    "sw_lon": -111.6694,
    "sw_label": "KFLG",
    "tw_tails": ["N26MR", "N35MH"],
    "tw_cycle_s": 15,
    "tw_trail": True,
    "tw_span_nm": 0,
    "sky_labels": True,
    "sky_mw": True,
    "sm_golden": True,
    "sm_twilight": True,
    "iss_track": True,
    "iss_footprint": True,
    "iss_night": True,
    "quake_period": "week",
    "quake_labels": True,
    "radar_animate": True,
    "radar_rings": True,
    "aurora_oval": True,
    "aurora_wind": True,
    "launch_sites": True,
    "launch_provider": True,
    "mw_home": True,
    "mw_legend": True,
    "dn_shade": True,
    "dn_sun": True,
    "atlas_stat_s": 35,
    "nc_segment_s": 45,
    "nc_speed": "brisk",
    "nc_outlines": True,
    "nc_traffic": True,
    "video_clip": "saber-intro",
    "video_speed": "1",
}


def parse_hhmm(value):
    """'22:00' (or '22') -> minutes since midnight, else None."""
    try:
        parts = str(value).strip().split(":")
        hour = int(parts[0])
        minute = int(parts[1]) if len(parts) > 1 else 0
        if 0 <= hour <= 23 and 0 <= minute <= 59:
            return hour * 60 + minute
    except (ValueError, IndexError):
        pass
    return None


def format_hhmm(minutes):
    return "%02d:%02d" % (minutes // 60, minutes % 60)


def load():
    cfg = dict(DEFAULTS)
    if os.path.exists(CONFIG_PATH):
        try:
            with open(CONFIG_PATH) as f:
                stored = json.load(f)
            # Migration (Nov 27): splash_hold_s shipped at 3.5 s
            # with no admin control, and every settings save wrote
            # that default back into the file, pinning it. A stored
            # 3.5 was never a choice, so it follows the new 10 s
            # default; any other stored value is the owner's and
            # stands.
            if stored.get("splash_hold_s") == 3.5:
                stored.pop("splash_hold_s")
            cfg.update(stored)
        except Exception:
            pass  # a corrupt config must never stop the map booting
    return cfg


def save(cfg):
    tmp = CONFIG_PATH + ".tmp"
    with open(tmp, "w") as f:
        json.dump(cfg, f, indent=2, sort_keys=True)
    os.replace(tmp, CONFIG_PATH)
