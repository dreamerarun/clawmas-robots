#!/usr/bin/env python3
"""Cut a WhatsApp session into a demo video (1920x1080, 30 fps).

Left: the live Isaac Sim window (wincap.py recording) and a feed of the commands Jingle ran.
Right: the WhatsApp conversation, redrawn from the OpenClaw gateway log (the real inbound texts, Jingle's real
replies and the real photos/videos it sent). Waiting time is sped up (labelled); the gaps while the owner was
typing on the phone are cut. The card Jingle sent is played full screen after its message.

    python3 edit_whatsapp.py RUN_DIR OUT.mp4 [--log /tmp/openclaw/openclaw-YYYY-MM-DD.log]
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

sys.path.insert(0, str(Path(__file__).parent))
from edit_demo import (BG, F_BOLD, F_REG, FPS, GOLD, H, RED, ROOT, W, Screen, font, load_logs, play,  # noqa: E402
                       title_card)

F_EMOJI = "/usr/share/fonts/truetype/noto/NotoColorEmoji.ttf"
WA_BG, WA_HEAD, WA_IN, WA_OUT = (11, 20, 26), (32, 44, 51), (32, 44, 51), (0, 92, 75)
PW = 720                                   # phone panel width
EMOJI_RE = re.compile("[\U0001F000-\U0001FAFF\u2600-\u27BF\u2B00-\u2BFF\u2190-\u21FF\u2300-\u23FF]\uFE0F?|\u200D")


# ------------------------------------------------------------------ text with colour emoji
class Typo:
    def __init__(self, size):
        self.f = font(F_REG, size)
        self.size = size
        self.ef = ImageFont.truetype(F_EMOJI, 109)
        self.cache = {}

    def emoji(self, ch):
        if ch not in self.cache:
            im = Image.new("RGBA", (136, 128), (0, 0, 0, 0))
            ImageDraw.Draw(im).text((0, 0), ch, font=self.ef, embedded_color=True)
            bb = im.getbbox() or (0, 0, 1, 1)
            im = im.crop(bb)
            h = int(self.size * 1.15)
            self.cache[ch] = im.resize((max(1, int(im.width * h / im.height)), h), Image.LANCZOS)
        return self.cache[ch]

    def runs(self, s):
        out, i = [], 0
        for m in EMOJI_RE.finditer(s):
            if m.start() > i:
                out.append(("t", s[i:m.start()]))
            if m.group() != "\u200D":
                out.append(("e", m.group().replace("\uFE0F", "")))
            i = m.end()
        if i < len(s):
            out.append(("t", s[i:]))
        return out

    def width(self, s):
        d = ImageDraw.Draw(Image.new("RGB", (1, 1)))
        return sum(d.textlength(t, font=self.f) if k == "t" else self.emoji(t).width + 2 for k, t in self.runs(s))

    def wrap(self, text, maxw):
        lines = []
        for para in text.split("\n"):
            words, cur = para.split(" "), ""
            for w in words:
                trial = (cur + " " + w) if cur else w
                if self.width(trial) <= maxw:
                    cur = trial
                else:
                    if cur:
                        lines.append(cur)
                    cur = w
            lines.append(cur)
        return lines

    def draw(self, im, xy, s, fill):
        d = ImageDraw.Draw(im)
        x, y = xy
        for k, t in self.runs(s):
            if k == "t":
                d.text((x, y), t, font=self.f, fill=fill)
                x += d.textlength(t, font=self.f)
            else:
                e = self.emoji(t)
                im.paste(e, (int(x), int(y + 1)), e)
                x += e.width + 2


def clean(text):
    text = re.sub("\u200D[\u2640\u2642]\uFE0F?", "", text or "")      # gendered ZWJ sequences: keep the base emoji
    text = re.sub(r"\*\*(.+?)\*\*", r"\1", text)
    text = re.sub(r"^\s*[-*] ", "• ", text, flags=re.M)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


# ------------------------------------------------------------------ the conversation from the gateway log
def conversation(log: Path, t0: float, t1: float):
    ev = []
    seen_in = set()
    for line in open(log):
        if '"inbound message"' not in line and "web-auto-reply" not in line:
            continue
        try:
            d = json.loads(line)
        except ValueError:
            continue
        t = dt.datetime.fromisoformat(d["_meta"]["date"].replace("Z", "+00:00")).timestamp()
        if not (t0 <= t <= t1):
            continue
        v = d.get("1")
        if not isinstance(v, dict):
            continue
        if "body" in v and "text" not in v and not str(v["body"]).startswith("[WhatsApp"):
            key = (round(t), v["body"])
            if key not in seen_in:
                seen_in.add(key)
                ev.append({"t": t, "who": "me", "text": v["body"]})
        elif "text" in v and v.get("to", "").startswith("+"):
            media = None
            if v.get("mediaUrl"):
                uid = Path(v["mediaUrl"]).name
                hits = list((Path.home() / ".openclaw" / "media" / "outbound").glob(f"*---{uid}")) or \
                    list((Path.home() / ".openclaw" / "media").rglob(uid))
                media = hits[0] if hits else None
            ev.append({"t": t, "who": "jingle", "text": clean(v.get("text") or ""), "media": media})
    return sorted(ev, key=lambda e: e["t"])


def thumb(path: Path, w=430):
    if path.suffix.lower() == ".mp4":
        tmp = Path("/tmp") / f"wa_thumb_{path.stem[:40]}.jpg"
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-ss", "1.5", "-i", str(path), "-frames:v", "1", str(tmp)])
        im = Image.open(tmp).convert("RGB")
    else:
        im = Image.open(path).convert("RGB")
    im = im.resize((w, int(im.height * w / im.width)))
    if path.suffix.lower() == ".mp4":
        d = ImageDraw.Draw(im, "RGBA")
        cx, cy = im.width // 2, im.height // 2
        d.ellipse((cx - 34, cy - 34, cx + 34, cy + 34), fill=(0, 0, 0, 150))
        d.polygon([(cx - 11, cy - 18), (cx - 11, cy + 18), (cx + 20, cy)], fill=(255, 255, 255, 230))
    return im


class Phone:
    def __init__(self, events, private=()):
        self.private = [w.lower() for w in private]
        self.ty = Typo(25)
        self.small = font(F_REG, 17)
        self.ev = events
        self.blocks = [self.render(e) for e in events]

    def render(self, e):
        maxw = 470
        lines, hide = [], []
        for para in (e["text"].split("\n") if e["text"] else []):     # blur whole paragraphs naming private items
            wl = self.ty.wrap(para, maxw)
            secret = any(w in para.lower() for w in self.private)
            lines += wl
            hide += [secret] * len(wl)
        tw = max([self.ty.width(l) for l in lines] + [0])
        th = len(lines) * 34
        img = thumb(e["media"]) if e.get("media") else None
        bw = max(tw, img.width if img else 0) + 28
        bh = th + (img.height + (10 if lines else 0) if img else 0) + 40
        b = Image.new("RGB", (int(bw), int(bh)), WA_OUT if e["who"] == "me" else WA_IN)
        y = 10
        if img:
            b.paste(img, (14, y))
            y += img.height + 10
        for l, secret in zip(lines, hide):
            self.ty.draw(b, (14, y), l, (233, 237, 239))
            if secret:
                box = (8, y - 4, int(bw) - 8, y + 34)
                b.paste(b.crop(box).filter(ImageFilter.GaussianBlur(9)).filter(ImageFilter.GaussianBlur(9)), box[:2])
            y += 34
        ts = dt.datetime.fromtimestamp(e["t"]).strftime("%H:%M") + ("  ✓✓" if e["who"] == "me" else "")
        d = ImageDraw.Draw(b)
        d.text((bw - 14 - d.textlength(ts, font=self.small), bh - 26), ts, font=self.small,
               fill=(83, 189, 235) if e["who"] == "me" else (140, 150, 156))
        mask = Image.new("L", b.size, 0)
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, b.width - 1, b.height - 1), 16, fill=255)
        return b, mask

    def at(self, t, typing):
        im = Image.new("RGB", (PW, H), WA_BG)
        d = ImageDraw.Draw(im)
        shown = [i for i, e in enumerate(self.ev) if e["t"] <= t]
        y = H - 24
        for i in reversed(shown):
            b, m = self.blocks[i]
            y -= b.height
            x = PW - 20 - b.width if self.ev[i]["who"] == "me" else 20
            if y + b.height < 96:
                break
            im.paste(b, (x, y), m)
            y -= 14
        d.rectangle((0, 0, PW, 92), fill=WA_HEAD)
        d.ellipse((22, 18, 78, 74), fill=(150, 20, 30))
        self.ty.draw(im, (36, 31), "🎄", (255, 255, 255))
        d.text((96, 16), "Jingle", font=font(F_BOLD, 30), fill=(233, 237, 239))
        d.text((96, 54), "typing…" if typing else "online", font=font(F_REG, 22),
               fill=(0, 200, 130) if typing else (140, 150, 156))
        d.text((PW - 250, 58), "WhatsApp · from gateway log", font=font(F_REG, 17), fill=(110, 120, 126))
        return im


def time_map(ev):
    """(src_start, src_end, speed) segments: each exchange at 1x around the messages, waits sped up, gaps cut."""
    segs = []
    i = 0
    while i < len(ev):
        if ev[i]["who"] != "me":
            i += 1
            continue
        t_in = ev[i]["t"]
        j = i + 1
        while j < len(ev) and ev[j]["who"] == "jingle":
            j += 1
        replies = ev[i + 1:j]
        t_rep = replies[-1]["t"] if replies else t_in + 3
        segs.append((t_in - 2.0, t_in + 1.5, 1.0))
        wait = (t_rep - 1.0) - (t_in + 1.5)
        if wait > 0:
            sp = 1.0 if wait < 6 else (3.0 if wait < 25 else (5.0 if wait < 60 else 8.0))
            segs.append((t_in + 1.5, t_rep - 1.0, sp))
        segs.append((t_rep - 1.0, t_rep + 4.0, 1.0))
        i = j
    return [(a, b, s) for a, b, s in segs if b > a]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("run", type=Path)
    ap.add_argument("out", type=Path)
    ap.add_argument("--private", action="append", default=[], help="blur chat paragraphs containing this text")
    ap.add_argument("--log", type=Path, default=Path("/tmp/openclaw") / f"openclaw-{dt.date.today():%Y-%m-%d}.log")
    a = ap.parse_args()
    t0 = float((a.run / "isaac_window.start").read_text())
    t1 = float((a.run / "rec_stop").read_text()) if (a.run / "rec_stop").exists() else t0 + 3600
    ev = conversation(a.log, t0, t1)
    print(f"{len(ev)} messages")
    phone = Phone(ev, a.private)
    screen = Screen(a.run / "isaac_window.mp4", t0)
    cmds = load_logs(t0, t1)
    tmp = a.out.with_suffix(".video.mp4")
    enc = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
                            "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-preset", "medium", "-crf", "19",
                            "-pix_fmt", "yuv420p", str(tmp)], stdin=subprocess.PIPE)
    put = lambda im: enc.stdin.write(im.tobytes())  # noqa: E731
    bg = screen.at(t0 + 1).crop((120, 30, 1000, 600))
    intro = title_card(bg, [("Clawmas Robots on WhatsApp", 96, GOLD),
                            ("I text Jingle from my phone; the robot room performs", 44, (255, 255, 255))],
                       ["left: the live Isaac Sim window + every command Jingle ran",
                        "right: the WhatsApp chat, redrawn from the OpenClaw gateway log (real messages and media)"])
    for _ in range(int(5 * FPS)):
        put(intro)
    tout = 5.0
    fh, fm, fs = font(F_BOLD, 30), font("/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf", 23), font(F_REG, 24)
    card_at = None
    cards = [e for e in ev if e.get("media") and "card_" in e["media"].name]
    for s0, s1, speed in time_map(ev):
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
            d.text((40, y0 + 14), "what Jingle runs  (exec allowlist: only clawmas and tracker)", font=fs, fill=(160, 170, 185))
            yy = y0 + 54
            for x in [x for x in cmds if x["t"] <= t][-6:]:
                col = (255, 205, 110) if x.get("cron") else ((120, 230, 140) if x["ok"] else (240, 110, 110))
                line = x["line"] if len(x["line"]) <= 76 else x["line"][:75] + "…"
                d.text((40, yy), line, font=fm, fill=col)
                yy += 34
            last_me = max([e["t"] for e in ev if e["who"] == "me" and e["t"] <= t] or [0])
            last_j = max([e["t"] for e in ev if e["who"] == "jingle" and e["t"] <= t] or [0])
            im.paste(phone.at(t, typing=last_me > last_j), (W - PW, 0))
            d.line((W - PW - 1, 0, W - PW - 1, H), fill=(50, 54, 64), width=2)
            if speed > 1:
                d.rounded_rectangle((1020, 130, 1165, 174), 10, fill=(60, 20, 24))
                d.text((1036, 136), f"▶▶ {speed:g}×", font=fh, fill=(255, 220, 220))
            put(im)
        tout += n / FPS
        for c in cards:                                  # the card arrived in this segment: play it full screen
            if s0 <= c["t"] < s1 and abs(s1 - (c["t"] + 4.0)) < 0.01 and card_at is None:
                card_at = tout
                tout += play(c["media"], put, "The card Jingle sent to my phone")
    outro = title_card(bg, [("Merry Clawmas!", 110, GOLD), ("github.com/dreamerarun/clawmas-robots", 40, (255, 255, 255))],
                       ["OpenClaw agent Jingle · NVIDIA Isaac Sim 5.1 · Nemotron 3.5 via Nebius"])
    for _ in range(int(5 * FPS)):
        put(outro)
    tout += 5
    enc.stdin.close()
    enc.wait()
    music = ROOT / "media" / "music.m4a"
    if card_at is not None:
        cp = cards[0]["media"]
        ce = card_at + float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                                             str(cp)], capture_output=True, text=True).stdout)
        fc = (f"[1:a]aloop=loop=-1:size=2e9,atrim=0:{tout:.2f},volume=0.2,"
              f"volume=enable='between(t,{card_at:.2f},{ce:.2f})':volume=0[bed];"
              f"[2:a]adelay={int(card_at * 1000)}|{int(card_at * 1000)}[card];"
              f"[bed][card]amix=inputs=2:duration=first:normalize=0,afade=t=out:st={tout - 2:.2f}:d=2[a]")
        cmd = ["ffmpeg", "-y", "-loglevel", "error", "-i", str(tmp), "-i", str(music), "-i", str(cp), "-filter_complex", fc]
    else:
        cmd = ["ffmpeg", "-y", "-loglevel", "error", "-i", str(tmp), "-i", str(music), "-filter_complex",
               f"[1:a]aloop=loop=-1:size=2e9,atrim=0:{tout:.2f},volume=0.2[a]"]
    subprocess.run(cmd + ["-map", "0:v", "-map", "[a]", "-c:v", "copy", "-c:a", "aac", "-b:a", "160k",
                          "-movflags", "+faststart", str(a.out)], check=True)
    tmp.unlink()
    print(f"wrote {a.out} ({tout:.1f} s)")


if __name__ == "__main__":
    main()
