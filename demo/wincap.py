#!/usr/bin/env python3
"""Record ONLY the Isaac Sim window's own contents (X11 per-window grab), even when other windows cover it.

    DISPLAY=:0 python3 wincap.py OUT.mp4 [fps]      # stops on SIGTERM; writes OUT.start (epoch seconds of frame 0)
"""
import signal
import subprocess
import sys
import time

from Xlib import X, display

out, fps = sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 15
W, H = 1004, 612          # the viewport part of the window (menu + toolbar + viewport)
d = display.Display()


def find(w):
    for c in w.query_tree().children:
        try:
            if c.get_wm_name() == "Isaac Sim Python 5.1.0":
                return c
        except Exception:  # noqa: BLE001
            pass
        f = find(c)
        if f:
            return f


win = find(d.screen().root)
if win is None:
    sys.exit("Isaac Sim window not found")
enc = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "bgr0", "-s", f"{W}x{H}",
                        "-r", str(fps), "-i", "-", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
                        "-pix_fmt", "yuv420p", out], stdin=subprocess.PIPE)
running = True
signal.signal(signal.SIGTERM, lambda *a: globals().__setitem__("running", False))
t0 = time.time()
open(out.rsplit(".", 1)[0] + ".start", "w").write(f"{t0:.3f}")
k = 0
while running:
    target = t0 + k / fps
    now = time.time()
    if now < target:
        time.sleep(target - now)
    img = win.get_image(0, 0, W, H, X.ZPixmap, 0xFFFFFFFF).data
    # keep the timeline exact: if we fell behind, repeat this frame
    while t0 + k / fps <= time.time() and running:
        enc.stdin.write(img)
        k += 1
enc.stdin.close()
enc.wait()
