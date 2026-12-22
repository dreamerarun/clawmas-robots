#!/usr/bin/env python3
"""Cut the recorded session into the demo video (1920x1080, 30 fps).

Inputs from record_demo.py's run folder: frames/ (chat, with timestamps), timeline.json, isaac_screen.mp4 +
screen_start.txt (desktop capture of the live Isaac Sim window), and the director log (what Jingle ran, when).
Layout: left = the live Isaac Sim window and a feed of the clawmas commands; right = the chat.
Waiting time (renders, model thinking) is sped up and labelled; nothing is re-ordered or invented.

    python3 edit_demo.py RUN_DIR OUT.mp4 [--card CARD.mp4]
"""
from __future__ import annotations

import argparse
import json
import subprocess
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parents[1]
W, H, FPS = 1920, 1080, 30
F_BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
F_REG = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
F_MONO = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"
F_SERIF = "/usr/share/fonts/truetype/dejavu/DejaVuSerifCondensed-BoldItalic.ttf"
BG = (14, 15, 19)
RED = (214, 40, 52)
GOLD = (240, 200, 110)


def font(p, s):
    return ImageFont.truetype(p, s)


def cli(cmd: dict) -> str:
    a = cmd.get("action")
    if a == "robot":
        s = f"clawmas robot {cmd.get('name')} {cmd.get('mode') or ''}".strip()
        return s + (f" --speed {cmd['speed']}" if cmd.get("speed") else "")
    if a == "clip":
        return f"clawmas clip {cmd.get('camera')} --seconds {cmd.get('seconds'):g}"
    if a == "snapshot":
        return f"clawmas snapshot {cmd.get('camera')}"
    if a == "greeting":
        s = f"clawmas greeting '{cmd.get('text')}'"
        return s + (f" --sub '{cmd['sub']}'" if cmd.get("sub") else "")
    if a in ("lights", "camera", "preset"):
        return f"clawmas {a} {cmd.get('mode') or cmd.get('name')}"
    if a in ("star", "fire"):
        return f"clawmas {a} {'on' if cmd.get('on') else 'off'}"
    return f"clawmas {a}"


class Chat:
    def __init__(self, d: Path):
        fs = sorted(d.glob("*.jpg"))
        self.t = np.array([float(f.stem.split("_")[1]) for f in fs])
        self.f = fs
        self.cache = (None, None)

    def at(self, t):
        i = int(np.searchsorted(self.t, t, side="right") - 1)
        i = max(0, min(i, len(self.f) - 1))
        if self.cache[0] != i:
            self.cache = (i, Image.open(self.f[i]).convert("RGB"))
        return self.cache[1]


class Screen:
    """Sequential reader of the Isaac Sim desktop capture (times must not go backwards)."""

    def __init__(self, mp4: Path, t0: float, w=1004, h=612, fps=15):
        self.p = subprocess.Popen(["ffmpeg", "-loglevel", "error", "-i", str(mp4), "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                                  stdout=subprocess.PIPE)
        self.w, self.h, self.fps, self.t0 = w, h, fps, t0
        self.k, self.img = -1, Image.new("RGB", (w, h))

    def at(self, t):
        want = int((t - self.t0) * self.fps)
        while self.k < want:
            b = self.p.stdout.read(self.w * self.h * 3)
            if len(b) < self.w * self.h * 3:
                break
            self.k += 1
            if self.k >= want:
                self.img = Image.frombytes("RGB", (self.w, self.h), b)
        return self.img


def time_map(tl):
    """Piecewise source-time segments with speeds: typing and replies at 1x, waiting at 3-6x."""
    segs = []
    ev = tl["events"]
    t = ev[0]["type"] - 2.0
    for e in ev:
        segs.append((t, e["send"] + 1.0, 1.0))                 # typing the message
        wait = e["done"] - 6.0 - (e["send"] + 1.0)
        speed = 1.0 if wait < 8 else (3.0 if wait < 40 else 5.0)
        segs.append((e["send"] + 1.0, e["done"] - 6.0, speed))  # Jingle working
        segs.append((e["done"] - 6.0, e["done"] + 2.5, 1.0))    # the reply arriving
        t = e["done"] + 2.5
    return [(a, b, s) for a, b, s in segs if b > a]


def title_card(bg: Image.Image, lines, sub=None):
    im = bg.resize((W, H)).filter(ImageFilter.GaussianBlur(14))
    im = Image.blend(im, Image.new("RGB", (W, H), (10, 6, 8)), 0.55)
    d = ImageDraw.Draw(im)
    y = H // 2 - 60 * len(lines)
    for i, (txt, size, col) in enumerate(lines):
        f = font(F_SERIF if i == 0 else F_BOLD, size)
        d.text(((W - d.textlength(txt, font=f)) / 2, y), txt, font=f, fill=col)
        y += int(size * 1.35)
    if sub:
        f = font(F_REG, 34)
        for s in sub:
            d.text(((W - d.textlength(s, font=f)) / 2, y + 20), s, font=f, fill=(225, 225, 225))
            y += 50
    return im


def load_logs(t0, t1):
    """Commands Jingle ran in [t0, t1]: robot room (director log) and tracker (incl. the cron jobs it created)."""
    import datetime as _dt
    import shlex
    ent = []
    f = ROOT / "logs" / "director.jsonl"
    for x in (f.read_text().splitlines() if f.exists() else []):
        x = json.loads(x)
        ent.append({"ts": x["ts"], "line": "$ " + cli(x["cmd"]), "ok": x["ok"]})
    f = ROOT / "logs" / "tracker.jsonl"
    for x in (f.read_text().splitlines() if f.exists() else []):
        x = json.loads(x)
        if "argv" in x:
            ent.append({"ts": x["ts"], "line": "$ tracker " + shlex.join(x["argv"]), "ok": True})
        elif x.get("cron") == "add":
            hhmm = x["at"][11:16]
            ent.append({"ts": x["ts"], "line": f"   ↳ OpenClaw cron job: remind on WhatsApp at {hhmm}", "ok": True, "cron": True})
    for x in ent:
        x["t"] = _dt.datetime.strptime(x["ts"], "%Y-%m-%d %H:%M:%S").timestamp()
    return sorted([x for x in ent if t0 - 5 <= x["t"] <= t1 + 5], key=lambda x: x["t"])


def session(run: Path, put, label: str) -> float:
    """Encode one recorded session (left: live Isaac Sim window + command feed, right: chat). Returns seconds."""
    tl = json.loads((run / "timeline.json").read_text())
    chat = Chat(run / "frames")
    screen = Screen(run / "isaac_window.mp4", float((run / "isaac_window.start").read_text()))
    t_start = tl["events"][0]["type"] - 2.0
    log = load_logs(t_start, tl["end"])
    fh, fm, fs = font(F_BOLD, 30), font(F_MONO, 23), font(F_REG, 24)
    tout = 0.0
    for s0, s1, speed in time_map(tl):
        n = int((s1 - s0) / speed * FPS)
        for k in range(n):
            t = s0 + k * speed / FPS
            im = Image.new("RGB", (W, H), BG)
            d = ImageDraw.Draw(im)
            sc = screen.at(t).resize((1160, int(612 * 1160 / 1004)))
            im.paste(sc, (20, 70))
            d.text((20, 20), "LIVE  ·  Isaac Sim 5.1 on this PC  ·  viewport = Jingle's camera", font=fh, fill=(255, 255, 255))
            d.ellipse((1150, 24, 1174, 48), fill=RED if int(t * 2) % 2 == 0 else (90, 20, 24))
            y0 = 70 + sc.height + 24
            d.rounded_rectangle((20, y0, 1180, H - 20), 14, fill=(22, 24, 30), outline=(50, 54, 64))
            d.text((40, y0 + 14), label, font=fs, fill=(160, 170, 185))
            yy = y0 + 54
            for x in [x for x in log if x["t"] <= t][-6:]:
                col = (255, 205, 110) if x.get("cron") else ((120, 230, 140) if x["ok"] else (240, 110, 110))
                line = x["line"] if len(x["line"]) <= 76 else x["line"][:75] + "…"
                d.text((40, yy), line, font=fm, fill=col)
                if not x.get("cron"):
                    d.text((1150, yy), "✓" if x["ok"] else "✗", font=fm, fill=col)
                yy += 34
            im.paste(chat.at(t), (W - 720, 0))
            d.line((W - 721, 0, W - 721, H), fill=(50, 54, 64), width=2)
            if speed > 1:
                d.rounded_rectangle((1020, 130, 1165, 174), 10, fill=(60, 20, 24))
                d.text((1036, 136), f"▶▶ {speed:g}×", font=fh, fill=(255, 220, 220))
            put(im)
        tout += n / FPS
    session.first = screen.at(t_start)
    return tout


def play(path: Path, put, caption: str, secs=None) -> float:
    p = subprocess.Popen(["ffmpeg", "-loglevel", "error", "-i", str(path), "-vf",
                          f"scale={W}:{H}:force_original_aspect_ratio=decrease,pad={W}:{H}:(ow-iw)/2:(oh-ih)/2", "-r", str(FPS),
                          "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], stdout=subprocess.PIPE)
    lab = font(F_BOLD, 34)
    k = 0
    last = None
    while True:
        b = p.stdout.read(W * H * 3)
        if len(b) < W * H * 3:
            break
        last = Image.frombytes("RGB", (W, H), b)
        im = last.copy()
        if k < 4 * FPS:
            d = ImageDraw.Draw(im)
            d.rounded_rectangle((30, 30, 60 + d.textlength(caption, font=lab), 90), 12, fill=(20, 10, 12))
            d.text((50, 40), caption, font=lab, fill=GOLD)
        put(im)
        k += 1
    while secs and k < secs * FPS and last is not None:     # a still image: hold it
        im = last.copy()
        d = ImageDraw.Draw(im)
        d.rounded_rectangle((30, 30, 60 + d.textlength(caption, font=lab), 90), 12, fill=(20, 10, 12))
        d.text((50, 40), caption, font=lab, fill=GOLD)
        put(im)
        k += 1
    return k / FPS


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("run", type=Path)
    ap.add_argument("out", type=Path)
    ap.add_argument("--card", type=Path)
    ap.add_argument("--run2", type=Path, help="second session (the work tracker)")
    ap.add_argument("--still2", type=Path, help="a picture from the second session to show full screen")
    a = ap.parse_args()
    out = a.out
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".video.mp4")
    enc = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
                            "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-preset", "medium", "-crf", "19",
                            "-pix_fmt", "yuv420p", str(tmp)], stdin=subprocess.PIPE)
    put = lambda im: enc.stdin.write(im.tobytes())  # noqa: E731
    t = 0.0
    # intro (background: the first frame of the first session's Isaac Sim window)
    tl = json.loads((a.run / "timeline.json").read_text())
    scr = Screen(a.run / "isaac_window.mp4", float((a.run / "isaac_window.start").read_text()))
    bg = scr.at(tl["events"][0]["type"]).crop((120, 30, 1000, 600))
    intro = title_card(bg, [("Clawmas Robots", 120, GOLD), ("text a room full of robots — they perform for you", 46, (255, 255, 255))],
                       ["OpenClaw agent “Jingle”  ×  live NVIDIA Isaac Sim 5.1 scene  ×  Nemotron 3.5",
                        "everything below is real, unscripted sessions, recorded on 22 Dec 2026"])
    for _ in range(int(5.0 * FPS)):
        put(intro)
    t += 5.0
    t += session(a.run, put, "what Jingle runs  (its exec allowlist permits only clawmas and tracker)")
    card_start = None
    if a.card:
        card_start = t
        t += play(a.card, put, "The card Jingle made, as it arrived in the chat")
    if a.run2:
        sec = title_card(bg, [("…and Jingle keeps your work list", 84, GOLD),
                              ("to-dos · reminders · meetings · purchases · bills · birthdays", 40, (255, 255, 255))],
                         ["reminders are OpenClaw cron jobs that message you on WhatsApp when something is due"])
        for _ in range(int(4.0 * FPS)):
            put(sec)
        t += 4.0
        t += session(a.run2, put, "what Jingle runs  (tracker commands + the cron jobs they schedule)")
        if a.still2:
            t += play(a.still2, put, "“Show my list”: Santa's list, hung in the robot room", secs=4.0)
    outro = title_card(bg, [("Merry Clawmas!", 110, GOLD),
                       ("OpenClaw does the directing; Isaac Sim does the performing", 40, (255, 255, 255))],
                       ["skills + persona + exec allowlist: only bin/clawmas and bin/tracker may run",
                        "WhatsApp or the Control UI · reminders via OpenClaw cron · media comes back in the chat",
                        "repo + setup in the post"])
    for _ in range(int(6.0 * FPS)):
        put(outro)
    t += 6.0
    enc.stdin.close()
    enc.wait()
    total = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(tmp)],
                                 capture_output=True, text=True).stdout.strip())
    music = ROOT / "media" / "music.m4a"
    if card_start is not None:
        ce = card_start + float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                                                str(a.card)], capture_output=True, text=True).stdout.strip())
        fc = (f"[1:a]aloop=loop=-1:size=2e9,atrim=0:{total:.2f},volume=0.22,"
              f"volume=enable='between(t,{card_start:.2f},{ce:.2f})':volume=0[bed];"
              f"[2:a]adelay={int(card_start * 1000)}|{int(card_start * 1000)}[card];"
              f"[bed][card]amix=inputs=2:duration=first:normalize=0,afade=t=out:st={total - 2:.2f}:d=2[a]")
        cmd = ["ffmpeg", "-y", "-loglevel", "error", "-i", str(tmp), "-i", str(music), "-i", str(a.card),
               "-filter_complex", fc, "-map", "0:v", "-map", "[a]"]
    else:
        fc = f"[1:a]aloop=loop=-1:size=2e9,atrim=0:{total:.2f},volume=0.22[a]"
        cmd = ["ffmpeg", "-y", "-loglevel", "error", "-i", str(tmp), "-i", str(music), "-filter_complex", fc,
               "-map", "0:v", "-map", "[a]"]
    subprocess.run(cmd + ["-c:v", "copy", "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", str(out)], check=True)
    tmp.unlink()
    print(f"wrote {out} ({total:.1f} s)")


if __name__ == "__main__":
    main()
