"""Admin web app - painter-clock v24 pattern (standing design rule):
sliders with live readouts for 0-100 values, project icon as favicon
and beside the header title, headed sections each with its own accent
color, and every action returning to the admin page itself (reboot via
an auto-refreshing interstitial back to admin).

Also serves /api/status: the Project Finder fingerprint - a JSON with
device-distinctive fields including the update state.
"""
import io
import os
import socket
import subprocess
import threading
import time

from flask import (Flask, jsonify, redirect, render_template_string,
                   request, send_file, url_for)

from ..core import config as config_mod
from ..core import updater

try:
    from ..modules.video import available_clips
except Exception:  # an older checkout without the video module
    def available_clips():
        return []

HERE = os.path.dirname(os.path.abspath(__file__))

ICON_KINDS = [("icon_ts", "Thunderstorm"), ("icon_sn", "Snow"),
              ("icon_ra", "Rain"), ("icon_fg", "Fog"), ("icon_gr", "Hail")]

PAGE = """<!DOCTYPE html>
<html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>LEDWALL Admin</title>
<link rel="icon" type="image/png" href="/icon.png">
<style>
 body{font-family:sans-serif;background:#111;color:#ddd;margin:0;padding:16px}
 header{display:flex;align-items:center;gap:12px;margin-bottom:8px}
 header img{width:40px;height:30px;image-rendering:pixelated}
 h1{font-size:22px;margin:0}
 section{border:1px solid #333;border-radius:8px;padding:12px 16px;margin:12px 0}
 section h2{margin:0 0 10px;font-size:16px}
 .a-display h2{color:#ffb000}.a-module h2{color:#4da3ff}
 .a-aquarium h2{color:#ffa040}
 .a-sky h2{color:#ff8a5c}.a-rotate h2{color:#c792ff}
 .a-tonight h2{color:#9db4ff}.a-sunmoon h2{color:#ffd76a}
.a-iss h2{color:#96e1ff}.a-quakes h2{color:#ffbe78}
.a-radar h2{color:#7ee787}.a-aurora h2{color:#d18aff}
.a-launch h2{color:#ffa94d}.a-worldwx h2{color:#6ebeff}
.a-daynight h2{color:#ffcf5c}
.a-tailwatch h2{color:#38e1c6}.a-cities h2{color:#f0a6ff}
.a-video h2{color:#ff5252}
.a-atlas h2{color:#e07a5f}
 .a-system h2{color:#7dd87d}.a-status h2{color:#ff7dd8}
 label{display:block;margin:8px 0 2px}
 input[type=range]{width:260px;vertical-align:middle}
 .val{display:inline-block;min-width:3em;text-align:right;font-weight:bold}
 button{background:#2a2a2a;color:#eee;border:1px solid #555;border-radius:6px;
        padding:6px 14px;cursor:pointer;margin-top:8px}
 .ok{color:#7dd87d}.warn{color:#ffb000}.dim{color:#999}
 img.frame{width:512px;max-width:100%;image-rendering:pixelated;border:1px solid #333}
</style></head><body>
<header><img src="/icon.png" alt=""><h1>LEDWALL Admin</h1></header>

<section class="a-status"><h2>Status</h2>
 {% if msg %}<div class="ok" style="margin-bottom:8px">{{ msg }}</div>{% endif %}
 <div>Module: <b>{{ state.module_name }}</b> &middot; Region: <b>{{ state.region }}</b></div>
 <div>Now showing: <b>{{ state.region }}</b></div>
 <div>Stations reporting: <b>{{ state.stations }}</b> &middot; Dots shown: <b>{{ state.dots }}</b></div>
 <div>Last data refresh: <b>{{ last_fetch }}</b></div>
 <div>Version: <b>{{ state.version }}</b> &middot;
 {% if state.update.available %}<span class="warn">Update available ({{ state.update.behind }} behind)</span>
 {% elif state.update.available == False %}<span class="ok">Up to date</span>
 {% else %}<span class="dim">Update state unknown</span>{% endif %}</div>
 <img class="frame" src="/frame.png" alt="current frame">
 <div><button type="button" onclick="refreshFrame()">Refresh view</button>
 <span class="dim" id="frameAsOf"></span></div>
<script>
function refreshFrame(){
  document.querySelector('img.frame').src='/frame.png?t='+Date.now();
  document.getElementById('frameAsOf').textContent=
    'as of '+new Date().toLocaleTimeString();
}
refreshFrame();
</script>
</section>

<form method="post" action="/save">
<section class="a-display"><h2>Display</h2>
 <label>Show on the wall
  <select name="module">{% for key, title in modules %}
   <option value="{{ key }}" {% if cfg.module == key %}selected{% endif %}>{{ title }}</option>{% endfor %}
  </select></label>
 <label>Brightness <span class="val" id="bv">{{ cfg.brightness }}</span></label>
 <input type="range" name="brightness" min="0" max="100" value="{{ cfg.brightness }}"
        oninput="document.getElementById('bv').textContent=this.value">
 <label>Night brightness <span class="val" id="nv">{{ cfg.night_brightness }}</span></label>
 <input type="range" name="night_brightness" min="0" max="100" value="{{ cfg.night_brightness }}"
        oninput="document.getElementById('nv').textContent=this.value">
 <label><input type="checkbox" name="night_mode" {% if cfg.night_mode %}checked{% endif %}>
        Night mode (dim to night brightness)</label>
 <label>Night hours
  <input type="text" name="night_start" value="{{ cfg.night_start }}" size="5"> to
  <input type="text" name="night_end" value="{{ cfg.night_end }}" size="5"> (24-hour)</label>
 <label><input type="checkbox" name="show_clock" {% if cfg.show_clock %}checked{% endif %}>
        Zulu clock (UTC, top-right corner)</label>
 <label>Boot splash hold
  <input type="number" name="splash_hold_s" min="0" max="60" step="1" value="{{ cfg.splash_hold_s }}"> seconds (shows the admin address at startup)</label>
 <div><button type="submit">Save settings</button></div>
</section>

<section class="a-rotate"><h2>Module Rotation</h2>
 <label class="chk"><input type="checkbox" name="module_rotate_on" {% if cfg.module_rotate_on %}checked{% endif %}> Rotate modules</label>
 <div style="margin:6px 0 6px 18px">
  {% for key, title in modules %}
  <label style="display:block;margin:4px 0"><input type="checkbox" name="rotmod_{{ key }}" {% if key in cfg.rotate_modules %}checked{% endif %}> {{ title }}</label>{% endfor %}
 </div>
 <label>Show each module for
  <input type="number" name="module_rotate_s" min="10" max="3600" step="10" value="{{ cfg.module_rotate_s }}"> seconds</label>
 <div class="dim">With Rotate modules on, the wall cycles through the checked modules, each for the interval above. With it off (or fewer than two checked), the wall stays on the "Show on the wall" module. The weather map's own region rotation keeps working while the map is up.</div>
 <div><button type="submit">Save settings</button></div>
</section>

<section class="a-module"><h2>Weather Map</h2>
 <label>Region
  <select name="region">{% for r in choices %}
   <option value="{{ r }}" {% if cfg.region == r %}selected{% endif %}>{{ r }}</option>{% endfor %}
  </select></label>
 <label>Home airport (flag)
  <input type="text" name="home_airport" value="{{ cfg.home_airport }}" size="6" maxlength="6"></label>
 <label>Rotate through regions (after the overview)
  <select name="rotate_regions" multiple size="6">{% for r in choices %}
   <option value="{{ r }}" {% if r in cfg.rotate_regions %}selected{% endif %}>{{ r }}</option>{% endfor %}
  </select></label>
 <label>Show each region for
  <input type="number" name="rotate_s" min="10" max="3600" step="10" value="{{ cfg.rotate_s }}"> seconds</label>
 <div class="dim">The wall shows the Region above first - the whole picture, for context - then cycles through the picked regions, each for the interval below, and back to the overview. Regions with no reporting airports of their own are not listed.</div>
 <label>Station dot size
  <select name="dot_size">
   <option value="1" {% if cfg.dot_size == 1 %}selected{% endif %}>1 LED</option>
   <option value="2" {% if cfg.dot_size != 1 %}selected{% endif %}>2x2 block</option>
  </select></label>
 <label><input type="checkbox" name="show_icons" {% if cfg.show_icons %}checked{% endif %}>
        Weather icons</label>
 <label><input type="checkbox" name="show_label" {% if cfg.show_label %}checked{% endif %}>
        Region label (auto-placed in open space)</label>
 <div style="margin:2px 0 6px 18px">
  {% for key, label in icon_kinds %}
  <label style="display:inline-block;margin:0 10px 0 0"><input type="checkbox" name="{{ key }}" {% if cfg[key] %}checked{% endif %}> {{ label }}</label>{% endfor %}
 </div>
 <label>Icon animation
  <select name="icon_anim">
   <option value="fade" {% if cfg.icon_anim == "fade" %}selected{% endif %}>Fade in/out</option>
   <option value="blink" {% if cfg.icon_anim == "blink" %}selected{% endif %}>Blink (lightning)</option>
   <option value="steady" {% if cfg.icon_anim == "steady" %}selected{% endif %}>Steady</option>
  </select></label>
 <label>Data refresh (seconds) <span class="val" id="rv">{{ cfg.refresh_s }}</span></label>
 <input type="range" name="refresh_s" min="60" max="1800" step="60" value="{{ cfg.refresh_s }}"
        oninput="document.getElementById('rv').textContent=this.value">
 <div style="margin-top:10px"><img src="/legend.png" alt="Map legend"
      style="max-width:100%;border:1px solid #333;border-radius:6px"></div>
 <div><button type="submit">Save settings</button></div>
</section>

<section class="a-aquarium"><h2>Aquarium</h2>
 <label>Fish
  <select name="aq_fish">
   <option value="quiet" {% if cfg.aq_fish == "quiet" %}selected{% endif %}>Quiet (a few fish)</option>
   <option value="lively" {% if cfg.aq_fish == "lively" %}selected{% endif %}>Lively</option>
   <option value="full" {% if cfg.aq_fish == "full" %}selected{% endif %}>Reef-full</option>
  </select></label>
 <label>Turtle crosses every
  <input type="number" name="aq_turtle_s" min="0" max="600" step="10" value="{{ cfg.aq_turtle_s }}"> seconds (0 = never)</label>
 <label class="chk"><input type="checkbox" name="aq_rays" {% if cfg.aq_rays %}checked{% endif %}> Surface light rays</label>
 <div class="dim">The depth is layered: far fish swim bluer and slower behind the rocks, near fish run warm and large in front - the color-depth effect put to work.</div>
 <div><button type="submit">Save settings</button></div>
</section>

<section class="a-cities"><h2>Night Cities</h2>
 <label>Seconds per city
  <input type="number" name="nc_segment_s" min="20" max="180" step="5" value="{{ cfg.nc_segment_s }}"></label>
 <label>Flight speed
  <select name="nc_speed">
   <option value="relaxed" {% if cfg.nc_speed == "relaxed" %}selected{% endif %}>Relaxed</option>
   <option value="brisk" {% if cfg.nc_speed == "brisk" %}selected{% endif %}>Brisk</option>
   <option value="frantic" {% if cfg.nc_speed == "frantic" %}selected{% endif %}>Frantic</option>
  </select></label>
 <label class="chk"><input type="checkbox" name="nc_outlines" {% if cfg.nc_outlines %}checked{% endif %}> Neon building outlines</label>
 <label class="chk"><input type="checkbox" name="nc_traffic" {% if cfg.nc_traffic %}checked{% endif %}> Street traffic</label>
 <div class="dim">A software 3D flight around night skylines - New York, Chicago, San Francisco, Seattle, Hong Kong and London in turn. Each city fades in from far away, gets a full orbit, then fades out as the camera climbs away. Landmarks are stacked-box silhouettes: the stepped spire, the twin-antenna tower, the pyramid, the Needle, the shard and the gherkin.</div>
 <div><button type="submit">Save settings</button></div>
</section>
<section class="a-video"><h2>Video Player</h2>
 <label>Clip
  <select name="video_clip">
   {% for c in clips %}<option value="{{ c }}" {% if cfg.video_clip == c %}selected{% endif %}>{{ c }}</option>{% endfor %}
  </select></label>
 <label>Playback speed
  <select name="video_speed">
   <option value="0.5" {% if cfg.video_speed == "0.5" %}selected{% endif %}>Half speed</option>
   <option value="1" {% if cfg.video_speed == "1" %}selected{% endif %}>Normal</option>
   <option value="2" {% if cfg.video_speed == "2" %}selected{% endif %}>Double</option>
  </select></label>
 <div class="dim">Plays a clip pre-converted to frames for the wall. Any clip dropped into the clips folder appears in the Clip list automatically, and the module menus above name this player after the clip it will play.</div>
 <div><button type="submit">Save settings</button></div>
</section>

<section class="a-sky"><h2>Overhead Aircraft</h2>
 <label>Scope range
  <select name="sw_range_nm">
   <option value="25" {% if cfg.sw_range_nm == 25 %}selected{% endif %}>25 nm (local traffic)</option>
   <option value="50" {% if cfg.sw_range_nm == 50 %}selected{% endif %}>50 nm</option>
   <option value="100" {% if cfg.sw_range_nm == 100 %}selected{% endif %}>100 nm (the wide sky)</option>
  </select></label>
 <label>Feed refresh
  <select name="sw_refresh_s">
   <option value="15" {% if cfg.sw_refresh_s == 15 %}selected{% endif %}>Every 15 seconds</option>
   <option value="30" {% if cfg.sw_refresh_s == 30 %}selected{% endif %}>Every 30 seconds</option>
   <option value="60" {% if cfg.sw_refresh_s == 60 %}selected{% endif %}>Every minute</option>
  </select></label>
 <label>Center latitude <input type="text" name="sw_lat" value="{{ cfg.sw_lat }}" size="10"></label>
 <label>Center longitude <input type="text" name="sw_lon" value="{{ cfg.sw_lon }}" size="10"></label>
 <label>Center label <input type="text" name="sw_label" value="{{ cfg.sw_label }}" maxlength="6" size="8"></label>
 <div class="dim">Live traffic from the free community ADS-B feed (adsb.lol) - no antenna, no account. Defaults center on KFLG; the center point lives only in this Pi's own settings. Dots glide between polls on each aircraft's reported track and speed, colored by altitude from warm (low) to violet (high). The right-hand box follows the nearest aircraft: operator, full type, tail number, and - for scheduled flights, via the free adsbdb lookup - its departure and destination.</div>
 <div style="margin-top:8px">Target colors - altitude (MSL):</div>
 <div style="line-height:2">
  <span style="white-space:nowrap"><span style="display:inline-block;width:10px;height:10px;background:#FF6E28"></span> Below 8,000 ft</span> &nbsp;
  <span style="white-space:nowrap"><span style="display:inline-block;width:10px;height:10px;background:#FFBE00"></span> 8,000-14,000</span> &nbsp;
  <span style="white-space:nowrap"><span style="display:inline-block;width:10px;height:10px;background:#00DC78"></span> 14,000-20,000</span> &nbsp;
  <span style="white-space:nowrap"><span style="display:inline-block;width:10px;height:10px;background:#00D2C8"></span> 20,000-28,000</span> &nbsp;
  <span style="white-space:nowrap"><span style="display:inline-block;width:10px;height:10px;background:#50A0FF"></span> 28,000-36,000</span> &nbsp;
  <span style="white-space:nowrap"><span style="display:inline-block;width:10px;height:10px;background:#BE78FF"></span> Above 36,000</span> &nbsp;
  <span style="white-space:nowrap"><span style="display:inline-block;width:10px;height:10px;background:#787878"></span> Ground / no altitude</span>
 </div>
 <div><button type="submit">Save settings</button></div>
</section>

<section class="a-tailwatch"><h2>Tail Watch</h2>
 <div style="display:grid;grid-template-columns:1fr 1fr;gap:0 14px">
  {% for t in tw_tails %}
  <label>Tail {{ loop.index }} <input type="text" name="tw_tail_{{ loop.index }}" value="{{ t }}" size="10" maxlength="10"></label>
  {% endfor %}
 </div>
 <label>Seconds per aircraft (when several are airborne)
  <input type="number" name="tw_cycle_s" min="5" max="120" step="5" value="{{ cfg.tw_cycle_s }}"></label>
 <label>Map scale
  <select name="tw_span_nm">
   <option value="0" {% if cfg.tw_span_nm == 0 %}selected{% endif %}>Automatic (frames the aircraft and home)</option>
   <option value="50" {% if cfg.tw_span_nm == 50 %}selected{% endif %}>50 nm</option>
   <option value="100" {% if cfg.tw_span_nm == 100 %}selected{% endif %}>100 nm</option>
   <option value="200" {% if cfg.tw_span_nm == 200 %}selected{% endif %}>200 nm</option>
   <option value="300" {% if cfg.tw_span_nm == 300 %}selected{% endif %}>300 nm</option>
   <option value="600" {% if cfg.tw_span_nm == 600 %}selected{% endif %}>600 nm</option>
  </select></label>
 <label class="chk"><input type="checkbox" name="tw_trail" {% if cfg.tw_trail %}checked{% endif %}> Breadcrumb trail behind the aircraft</label>
 <div class="dim">Up to twelve tail numbers, followed on the same free ADS-B feed as Overhead Aircraft (adsb.lol) - no account and nothing to pay. When a watched tail is airborne, the wall shows a map of it: its trail, altitude, speed and heading, and how far it is from the Overhead Aircraft center point. Automatic scale frames the aircraft and that center point together; a fixed scale stays centred on the aircraft. With several airborne the view cycles between them; with none, a quiet board lists each tail and when it was last seen. A tail the feed cannot see (out of receiver coverage, or not broadcasting) simply reads as not seen.</div>
 <div><button type="submit">Save settings</button></div>
</section>

<section class="a-tonight"><h2>Tonight's Sky</h2>
 <label class="chk"><input type="checkbox" name="sky_labels" {% if cfg.sky_labels %}checked{% endif %}> Star and planet labels</label>
 <label class="chk"><input type="checkbox" name="sky_mw" {% if cfg.sky_mw %}checked{% endif %}> Milky Way band</label>
 <div class="dim">The sky over the wall's location (the Overhead Aircraft center point), computed on the Pi - no feed. By night the dome is live; by day it previews tonight as it will look when astronomical twilight ends. The column lists sunset, full dark, moonrise and phase, and the planets that are up.</div>
 <div><button type="submit">Save settings</button></div>
</section>

<section class="a-sunmoon"><h2>Sun and Moon</h2>
 <label class="chk"><input type="checkbox" name="sm_golden" {% if cfg.sm_golden %}checked{% endif %}> Golden-hour shading on the sun path</label>
 <label class="chk"><input type="checkbox" name="sm_twilight" {% if cfg.sm_twilight %}checked{% endif %}> Twilight ticks (civil and astronomical)</label>
 <div class="dim">Today's sun path with sunrise, sunset, day length and solar noon, and the moon at its true phase with its age and rise/set times - all computed on the Pi from the same location.</div>
 <div><button type="submit">Save settings</button></div>
</section>
<section class="a-iss"><h2>ISS Tracker</h2>
 <label class="chk"><input type="checkbox" name="iss_track" {% if cfg.iss_track %}checked{% endif %}> Ground track (the last and next 45 minutes)</label>
 <label class="chk"><input type="checkbox" name="iss_footprint" {% if cfg.iss_footprint %}checked{% endif %}> Footprint circle (where the station is above the horizon)</label>
 <label class="chk"><input type="checkbox" name="iss_night" {% if cfg.iss_night %}checked{% endif %}> Shade the night side of the Earth</label>
 <div class="dim">The station's elements come from CelesTrak every six hours and are propagated on the Pi; the strip shows altitude, speed and position, plus the next pass over the Skywatch center point - or a live elevation while a pass is in progress.</div>
 <div><button type="submit">Save settings</button></div>
</section>
<section class="a-radar"><h2>Live Radar</h2>
 <label class="chk"><input type="checkbox" name="radar_animate" {% if cfg.radar_animate %}checked{% endif %}> Animate (loop the last hour of frames)</label>
 <label class="chk"><input type="checkbox" name="radar_rings" {% if cfg.radar_rings %}checked{% endif %}> Range rings around home (50 / 100 / 150 miles)</label>
 <div class="dim">NEXRAD reflectivity over the Southwest from the RainViewer mosaic, refreshed every five minutes. Cities and the amber home marker stay on top of the echoes so the geography reads under weather.</div>
 <div><button type="submit">Save settings</button></div>
</section>
<section class="a-aurora"><h2>Aurora &amp; Space Weather</h2>
 <label class="chk"><input type="checkbox" name="aurora_oval" {% if cfg.aurora_oval %}checked{% endif %}> Aurora forecast oval (NOAA OVATION model)</label>
 <label class="chk"><input type="checkbox" name="aurora_wind" {% if cfg.aurora_wind %}checked{% endif %}> Solar wind line (speed and Bz)</label>
 <div class="dim">The oval is NOAA's 30-60 minute aurora probability forecast; the strip adds the planetary K index and the live solar wind from the L1 monitors. At this latitude the aurora needs about Kp 7 to reach the northern horizon.</div>
 <div><button type="submit">Save settings</button></div>
</section>
<section class="a-worldwx"><h2>World Weather</h2>
 <label class="chk"><input type="checkbox" name="mw_home" {% if cfg.mw_home %}checked{% endif %}> Home airport marker (amber ring)</label>
 <label class="chk"><input type="checkbox" name="mw_legend" {% if cfg.mw_legend %}checked{% endif %}> Flight-category legend</label>
 <div class="dim">The whole earth in the info modules' style: every reporting airport as a flight-category dot in the classic colors (green VFR, blue MVFR, red IFR, magenta LIFR), from the same aviationweather.gov feed as the weather map, refreshed every 15 minutes. The strip counts who is reporting and tallies the categories.</div>
 <div><button type="submit">Save settings</button></div>
</section>
<section class="a-daynight"><h2>Day &amp; Night</h2>
 <label class="chk"><input type="checkbox" name="dn_shade" {% if cfg.dn_shade %}checked{% endif %}> Shade the night side</label>
 <label class="chk"><input type="checkbox" name="dn_sun" {% if cfg.dn_sun %}checked{% endif %}> Sun marker where the sun is overhead</label>
 <div class="dim">The whole earth split by the sun: the bright line is the terminator - sunrise on one side, sunset on the other - computed from the sun's position and redrawn every two minutes as it sweeps west. The strip gives the subsolar point, where it is solar noon on Earth right now.</div>
 <div><button type="submit">Save settings</button></div>
</section>
<section class="a-atlas"><h2>World in Numbers</h2>
 <label>Seconds per statistic
  <input type="number" name="atlas_stat_s" min="15" max="120" step="5" value="{{ cfg.atlas_stat_s }}"> (each fades into the next)</label>
 <div class="dim">The atlas: every country filled by a statistic - population, density, GDP per capita, life expectancy, forest, internet, urban share, median age, weather stations from the wall's own directory, and live earthquake counts. The figures (Our World in Data) are baked into the wall and refreshed about yearly; the earthquake counts update every half hour.</div>
 <div><button type="submit">Save settings</button></div>
</section>
<section class="a-launch"><h2>Rocket Launch Board</h2>
 <label class="chk"><input type="checkbox" name="launch_sites" {% if cfg.launch_sites %}checked{% endif %}> Area map in the header (CONUS, home marked, next pad ringed)</label>
 <label class="chk"><input type="checkbox" name="launch_provider" {% if cfg.launch_provider %}checked{% endif %}> Provider name on the next-launch line</label>
 <div class="dim">Launches within 1,100 miles of home from Launch Library 2 (The Space Devs), refreshed every 30 minutes - in practice Vandenberg, plus Starbase, Texas as a long shot; everything farther is below our horizon. Each launch with a firm time is tagged VISIBLE (twilight: sun just down, plume still sunlit - the ones worth going outside for) or POSSIBLY VISIBLE (dark; look for the burn); daylight launches carry no tag - the plume washes out. When the next launch carries a tag, the header gives the compass point, height and local window to watch instead of the map. A launch only dated to the day or month shows NET with its date and no tag. Statuses: GO green, TBD/TBC amber, HOLD orange.</div>
 <div><button type="submit">Save settings</button></div>
</section>
<section class="a-quakes"><h2>Earthquake Map</h2>
 <label>Show events from
  <select name="quake_period">
   <option value="day" {% if cfg.quake_period == 'day' %}selected{% endif %}>the past 24 hours</option>
   <option value="week" {% if cfg.quake_period == 'week' %}selected{% endif %}>the past 7 days</option>
  </select></label>
 <label class="chk"><input type="checkbox" name="quake_labels" {% if cfg.quake_labels %}checked{% endif %}> Label the three largest events</label>
 <div class="dim">Every M4.5+ earthquake in the USGS feed, sized by magnitude and fading with age; M6+ events get a ring. The strip gives the count, the largest event and the most recent one.</div>
 <div><button type="submit">Save settings</button></div>
</section>
</form>

<section class="a-system"><h2>System</h2>
 <form method="post" action="/update/check" style="display:inline">
   <button type="submit">Check for updates</button></form>
 <form method="post" action="/update/apply" style="display:inline">
   <button type="submit">Update now</button></form>
 <form method="post" action="/reboot" style="display:inline">
   <button type="submit">Reboot</button></form>
 <div class="dim">Admin address: http://{{ ip }}:{{ port }} &middot; Project Finder: /api/status</div>
</section>
</body></html>"""

REBOOT_PAGE = """<!DOCTYPE html><html><head><meta charset="utf-8">
<title>Rebooting</title><meta http-equiv="refresh" content="45;url=/">
<style>body{font-family:sans-serif;background:#111;color:#ddd;padding:16px}</style>
</head><body><h2>Rebooting&hellip;</h2>
<p>This page returns to the admin page automatically in about 45 seconds.</p>
</body></html>"""


def _iface_ips():
    """Non-loopback IPv4 addresses on this machine's interfaces,
    wireless first, then wired. The stdlib has no portable way
    to list interface addresses, so this uses the Linux ioctl -
    the wall is a Pi, and on any other platform it simply finds
    nothing and the caller falls back."""
    import fcntl
    import struct
    try:
        names = [name for _, name in socket.if_nameindex()]
    except Exception:
        return []
    names.sort(key=lambda n: (not n.startswith(("wlan", "wl")),
                              not n.startswith(("eth", "en"))))
    ips = []
    for name in names:
        if name == "lo":
            continue
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            packed = struct.pack("256s", name.encode()[:15])
            addr = fcntl.ioctl(s.fileno(), 0x8915, packed)[20:24]
            s.close()
            ip = socket.inet_ntoa(addr)
            if not ip.startswith("127.") and ip != "0.0.0.0":
                ips.append(ip)
        except Exception:
            continue
    return ips


def local_ip(wait_s=0):
    """The address the admin page answers on. First choice is
    the source address the kernel picks for an outbound packet
    (the interface with the default route). If that comes back
    loopback - the network wasn't up yet when the service
    started, the failure that put 127.0.0.1 on the splash on
    Nov 27 - fall back to the interface list, and if wait_s is
    given, keep trying for that long before giving up: a boot
    race should cost seconds, not the address."""
    deadline = time.time() + wait_s
    while True:
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.connect(("8.8.8.8", 80))
            ip = s.getsockname()[0]
            s.close()
            if not ip.startswith("127.") and ip != "0.0.0.0":
                return ip
        except Exception:
            pass
        ips = _iface_ips()
        if ips:
            return ips[0]
        if time.time() >= deadline:
            return "127.0.0.1"
        time.sleep(2)


def create_app(state, regions, modules=None):
    if modules is None:
        modules = [("metar_map", "Weather map")]
    app = Flask(__name__)
    app.config["state"] = state
    app.config["regions"] = regions

    @app.route("/")
    def index():
        cfg = config_mod.load()
        last = ("never" if not state.last_fetch else
                time.strftime("%H:%M:%S", time.localtime(state.last_fetch)))
        # The region pickers skip regions with no reporting
        # airports - except any the owner is actually using, so
        # saving the page can never silently drop a setting.
        empty = getattr(state, "empty_regions", None) or set()
        in_use = {cfg.get("region")} | set(cfg.get("rotate_regions",
                                                  []))
        choices = [r for r in regions
                   if r not in empty or r in in_use]
        tw = [str(t) for t in (cfg.get("tw_tails") or [])][:12]
        tw += [""] * (12 - len(tw))
        # The module menus name the video player after the clip it
        # will play, so the pick list says what is actually on it
        # (the owner's ask, Dec 25).
        clips = available_clips()
        clip = cfg.get("video_clip")
        if clip not in clips:
            clip = clips[0] if clips else None
        shown = [(key, "Video Player: " + clip
                  if key == "video" and clip else title)
                 for key, title in modules]
        return render_template_string(
            PAGE, cfg=cfg, state=state, regions=regions,
            choices=choices, modules=shown, tw_tails=tw, clips=clips,
            last_fetch=last, ip=local_ip(), port=5000,
            msg=request.args.get("msg", ""), icon_kinds=ICON_KINDS)

    @app.route("/api/status")
    def api_status():
        return jsonify({
            "device": "ledwall",
            "title": "LEDWALL",
            "version": state.version,
            "module": state.module_name,
            "region": state.region,
            "stations": state.stations,
            "dots": state.dots,
            "last_fetch": state.last_fetch,
            "update_available": state.update.get("available"),
            "update_behind": state.update.get("behind"),
            "admin": "http://%s:5000" % local_ip(),
        })

    @app.route("/icon.png")
    def icon():
        # Generated fresh on each request (never kept in git or cached
        # to disk): a light-background miniature of the region map.
        from ..core import render
        from ..core.regions import get_region
        cfg = config_mod.load()
        img = render.render_icon(get_region(cfg["region"]))
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        buf.seek(0)
        return send_file(buf, mimetype="image/png")

    @app.route("/legend.png")
    def legend():
        from ..core import render
        buf = io.BytesIO()
        render.render_legend().save(buf, format="PNG")
        buf.seek(0)
        return send_file(buf, mimetype="image/png")

    @app.route("/frame.png")
    def frame():
        if state.frame is None:
            return ("no frame yet", 503)
        buf = io.BytesIO()
        state.frame.save(buf, format="PNG")
        buf.seek(0)
        return send_file(buf, mimetype="image/png")

    @app.route("/save", methods=["POST"])
    def save():
        cfg = config_mod.load()
        mod = request.form.get("module", cfg.get("module", "metar_map"))
        if mod in dict(modules):
            cfg["module"] = mod  # an unknown module name is ignored
        cfg["module_rotate_on"] = "module_rotate_on" in request.form
        cfg["rotate_modules"] = [
            key for key, _title in modules
            if "rotmod_" + key in request.form]
        try:
            module_rotate_s = int(request.form.get(
                "module_rotate_s", cfg.get("module_rotate_s", 120)))
        except ValueError:
            module_rotate_s = cfg.get("module_rotate_s", 120)
        cfg["module_rotate_s"] = min(3600, max(10, module_rotate_s))
        aq_fish = request.form.get("aq_fish", cfg.get("aq_fish"))
        if aq_fish in ("quiet", "lively", "full"):
            cfg["aq_fish"] = aq_fish  # unknown densities are ignored
        try:
            turtle = int(request.form.get(
                "aq_turtle_s", cfg.get("aq_turtle_s", 90)))
        except ValueError:
            turtle = cfg.get("aq_turtle_s", 90)
        cfg["aq_turtle_s"] = 0 if turtle == 0 else min(
            600, max(20, turtle))
        cfg["aq_rays"] = "aq_rays" in request.form
        try:
            cfg["nc_segment_s"] = min(180, max(20, int(
                request.form.get("nc_segment_s",
                                 cfg.get("nc_segment_s", 45)))))
        except (TypeError, ValueError):
            pass  # keep the previous segment length
        if request.form.get("nc_speed") in ("relaxed", "brisk",
                                            "frantic"):
            cfg["nc_speed"] = request.form["nc_speed"]
        cfg["nc_outlines"] = "nc_outlines" in request.form
        cfg["nc_traffic"] = "nc_traffic" in request.form
        if request.form.get("video_clip") in available_clips():
            cfg["video_clip"] = request.form["video_clip"]
        if request.form.get("video_speed") in ("0.5", "1", "2"):
            cfg["video_speed"] = request.form["video_speed"]
        for key, allowed in (("sw_range_nm", (25, 50, 100)),
                             ("sw_refresh_s", (15, 30, 60))):
            try:
                v = int(request.form.get(key, cfg.get(key)))
                if v in allowed:
                    cfg[key] = v  # off-list values are ignored
            except (TypeError, ValueError):
                pass
        for key, lo, hi in (("sw_lat", -90.0, 90.0),
                            ("sw_lon", -180.0, 180.0)):
            try:
                v = float(request.form.get(key, cfg.get(key)))
                if lo <= v <= hi:
                    cfg[key] = v
            except (TypeError, ValueError):
                pass  # keep the previous coordinate
        sw_label = "".join(ch for ch in request.form.get(
            "sw_label", cfg.get("sw_label", "KFLG")) if ch.isalnum())
        if sw_label:
            cfg["sw_label"] = sw_label[:6].upper()
        tails = []
        for i in range(1, 13):
            t = "".join(ch for ch in request.form.get(
                "tw_tail_%d" % i, "").upper() if ch.isalnum())
            if t and t not in tails:
                tails.append(t)
        cfg["tw_tails"] = tails[:12]
        try:
            cfg["tw_cycle_s"] = min(120, max(5, int(
                request.form.get("tw_cycle_s",
                                 cfg.get("tw_cycle_s", 15)))))
        except (TypeError, ValueError):
            pass  # keep the previous pace
        cfg["tw_trail"] = "tw_trail" in request.form
        try:
            cfg["tw_span_nm"] = int(request.form.get(
                "tw_span_nm", cfg.get("tw_span_nm", 0)))
        except (TypeError, ValueError):
            cfg["tw_span_nm"] = 0
        if cfg["tw_span_nm"] not in (0, 50, 100, 200, 300, 600):
            cfg["tw_span_nm"] = 0
        for key in ("sky_labels", "sky_mw", "sm_golden", "sm_twilight",
                    "iss_track", "iss_footprint", "iss_night",
                    "quake_labels", "radar_animate", "radar_rings",
                    "aurora_oval", "aurora_wind",
                    "launch_sites", "launch_provider",
                    "mw_home", "mw_legend", "dn_shade", "dn_sun"):
            cfg[key] = key in request.form
        if request.form.get("quake_period") in ("day", "week"):
            cfg["quake_period"] = request.form["quake_period"]
        try:
            cfg["splash_hold_s"] = min(60.0, max(0.0, float(
                request.form.get("splash_hold_s",
                                 cfg.get("splash_hold_s", 10)))))
        except (TypeError, ValueError):
            pass  # keep the previous hold
        try:
            cfg["atlas_stat_s"] = min(120, max(15, int(
                request.form.get("atlas_stat_s",
                                 cfg.get("atlas_stat_s", 35)))))
        except (TypeError, ValueError):
            pass  # keep the previous pace
        cfg["brightness"] = int(request.form.get("brightness", cfg["brightness"]))
        cfg["night_brightness"] = int(request.form.get(
            "night_brightness", cfg["night_brightness"]))
        cfg["night_mode"] = "night_mode" in request.form
        for key in ("night_start", "night_end"):
            parsed = config_mod.parse_hhmm(request.form.get(key, ""))
            if parsed is not None:
                cfg[key] = config_mod.format_hhmm(parsed)
            # an unreadable time keeps the previous value, never junk
        cfg["show_clock"] = "show_clock" in request.form
        cfg["region"] = request.form.get("region", cfg["region"])
        home = request.form.get("home_airport",
                                cfg.get("home_airport", ""))
        cfg["home_airport"] = "".join(
            ch for ch in home.upper() if ch.isalnum())[:6]
        cfg["rotate_regions"] = [
            r for r in request.form.getlist("rotate_regions")
            if r in regions]
        try:
            rotate_s = int(request.form.get(
                "rotate_s", cfg.get("rotate_s", 120)))
        except ValueError:
            rotate_s = cfg.get("rotate_s", 120)
        cfg["rotate_s"] = min(3600, max(10, rotate_s))
        cfg["dot_size"] = int(request.form.get("dot_size",
                                               cfg.get("dot_size", 2)))
        if cfg["dot_size"] not in (1, 2):
            cfg["dot_size"] = 2
        cfg["show_icons"] = "show_icons" in request.form
        cfg["show_label"] = "show_label" in request.form
        for key in ("icon_ts", "icon_sn", "icon_ra", "icon_fg", "icon_gr"):
            cfg[key] = key in request.form
        anim = request.form.get("icon_anim", cfg.get("icon_anim", "fade"))
        cfg["icon_anim"] = anim if anim in ("fade", "blink", "steady") \
            else "fade"
        cfg["refresh_s"] = int(request.form.get("refresh_s", cfg["refresh_s"]))
        try:
            config_mod.save(cfg)
        except OSError:
            return redirect(url_for("index", msg="Could not write config.json (read-only location) - settings not saved."))
        return redirect(url_for("index", msg="Settings saved - changes apply live, no restart needed."))

    @app.route("/update/check", methods=["POST"])
    def update_check():
        state.update = updater.check_update()
        return redirect(url_for("index", msg="Update check complete."))

    @app.route("/update/apply", methods=["POST"])
    def update_apply():
        ok, message = updater.apply_update()
        if ok:
            state.update = updater.check_update()
            return redirect(url_for("index", msg="Updated: %s - reboot to run the new code." % message))
        return redirect(url_for("index", msg="Update failed: %s" % message))

    @app.route("/reboot", methods=["POST"])
    def reboot():
        def _later():
            time.sleep(2)
            subprocess.run(["sudo", "reboot"])
        threading.Thread(target=_later, daemon=True).start()
        return REBOOT_PAGE

    return app


def serve(state, regions, modules=None, port=5000):
    create_app(state, regions, modules).run(
        host="0.0.0.0", port=port, threaded=True)
