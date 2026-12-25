"""Module: Video Player.

Plays short clips that were pre-converted to JPEG frame sequences
for the wall (256x192, 20 fps). A clip lives in data/clips/ either
as a folder of f####.jpg frames or as a <name>.b64 bundle - base64
of a stored (uncompressed) zip of the frames. The bundle form
exists because the GitHub snapshot sync only carries text files;
bundles are decoded into memory on first use and nothing is
written to disk.

Any clip dropped into data/clips/ appears in the admin Clip
dropdown automatically, so future videos need no code change:
convert to 256x192 @ 20 fps, zip the frames, base64 the zip into
data/clips/<name>.b64 (or copy a frame folder in directly).
"""
import base64
import io
import os
import zipfile

from PIL import Image, ImageDraw

from .base import Module

W, H = 256, 192
CLIPS_DIR = os.path.join(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))), "data", "clips")


def available_clips():
    names = set()
    try:
        entries = os.listdir(CLIPS_DIR)
    except OSError:
        return []
    for entry in entries:
        if entry.endswith(".b64"):
            names.add(entry[:-4])
        elif os.path.isdir(os.path.join(CLIPS_DIR, entry)):
            names.add(entry)
    return sorted(names)


def load_frames(name):
    """-> list of JPEG byte strings, in play order."""
    folder = os.path.join(CLIPS_DIR, name)
    if os.path.isdir(folder):
        out = []
        for f in sorted(os.listdir(folder)):
            if f.lower().endswith((".jpg", ".jpeg")):
                with open(os.path.join(folder, f), "rb") as fh:
                    out.append(fh.read())
        return out
    with open(os.path.join(CLIPS_DIR, name + ".b64"), "rb") as fh:
        raw = zipfile.ZipFile(io.BytesIO(base64.b64decode(fh.read())))
    return [raw.read(n) for n in sorted(raw.namelist())
            if n.lower().endswith((".jpg", ".jpeg"))]


class VideoModule(Module):
    name = "video"
    title = "Video Player"
    tick_s = 0.05  # 20 fps: one frame per tick at 1x speed

    def setup(self, config):
        self.config = config
        self._clip = None
        self._frames = []
        self._pos = 0.0
        self.dot_count = 0

    def _ensure_clip(self):
        want = self.config.get("video_clip") or ""
        clips = available_clips()
        if want not in clips:
            want = clips[0] if clips else None
        if want != self._clip:
            self._clip = want
            self._pos = 0.0
            try:
                self._frames = load_frames(want) if want else []
            except Exception:
                self._frames = []
            self.dot_count = len(self._frames)

    def draw(self, ctx):
        self._ensure_clip()
        if not self._frames:
            img = Image.new("RGB", (W, H), (0, 0, 0))
            ImageDraw.Draw(img).text((12, 88), "No video clips found",
                                     fill=(150, 150, 150))
            return img
        try:
            speed = float(self.config.get("video_speed", "1"))
        except (TypeError, ValueError):
            speed = 1.0
        idx = int(self._pos) % len(self._frames)
        img = Image.open(io.BytesIO(self._frames[idx])).convert("RGB")
        self._pos += speed
        self.dot_count = idx + 1
        return img

    def admin_fields(self):
        return [
            {"key": "video_clip", "label": "Clip", "type": "select",
             "options": available_clips() or ["(none)"]},
            {"key": "video_speed", "label": "Playback speed",
             "type": "select", "options": ["0.5", "1", "2"]},
        ]
