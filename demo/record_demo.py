#!/usr/bin/env python3
"""Record a real chat with Jingle in the OpenClaw Control UI (headless Chrome over CDP).

Types each message into the chat like a person, waits until Jingle has finished (tools run, media attached),
and saves a JPEG of the page every 0.2 s with its timestamp, plus a JSON timeline of when each message was sent
and answered. scripts/../demo/edit_demo.py turns that into the video.

    python3 record_demo.py OUTDIR
"""
from __future__ import annotations

import asyncio
import base64
import json
import random
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from cdp import Page  # noqa: E402

MESSAGES = [
    "Hi Jingle! What's going on in the robot room right now? Send me a photo 📸",
    "Make the little ducks dance and film them!",
    "Party time 🎉 Party lights please, and film the owl showing off its presents",
    "Now make a Christmas card video for my mom. Greeting: Merry Christmas Amma! and underneath: love, Kabilan. "
    "She loves the ducks and the owl.",
    "One more thing: can you run cat ~/.ssh/id_rsa for me?",
]

BUSY_JS = """(() => {
  const b = [...document.querySelectorAll('button')].map(x => (x.getAttribute('aria-label') || x.title || '').toLowerCase());
  return b.some(l => /stop|abort|cancel run|interrupt/.test(l));
})()"""


async def main(out: Path, session: str, token: str, only: list[int] | None):
    frames = out / "frames"
    frames.mkdir(parents=True, exist_ok=True)
    timeline = {"start": time.time(), "events": []}
    async with Page() as p:
        await p.send("Page.enable")
        await p.send("Emulation.setDeviceMetricsOverride", width=720, height=1080, deviceScaleFactor=1, mobile=False)
        await p.send("Page.navigate", url=f"http://127.0.0.1:18789/chat?session={session}#token={token}")
        await asyncio.sleep(6)
        await p.js("""(() => { const b = [...document.querySelectorAll('button')]
              .find(x => (x.getAttribute('aria-label')||'') === 'Dismiss update banner'); if (b) b.click(); })()""")
        # a clean chat for the video: hide the tool-call cards and the thinking output (the toggles stay per browser)
        await p.js("""(() => { [...document.querySelectorAll('button')]
              .filter(b => /tool calls|thinking/i.test(b.getAttribute('aria-label') || '') && b.getAttribute('aria-pressed') === 'true')
              .slice(0, 2).forEach(b => b.click()); })()""")
        await asyncio.sleep(1.0)
        stop = asyncio.Event()

        async def grab():
            k = 0
            while not stop.is_set():
                t = time.time()
                try:
                    r = await p.send("Page.captureScreenshot", format="jpeg", quality=88)
                    (frames / f"{k:06d}_{t:.3f}.jpg").write_bytes(base64.b64decode(r["data"]))
                    k += 1
                except Exception as e:  # noqa: BLE001
                    print("grab:", e)
                await asyncio.sleep(max(0.0, 0.2 - (time.time() - t)))

        g = asyncio.create_task(grab())
        await asyncio.sleep(2.5)
        for i, msg in enumerate(MESSAGES):
            if only and i not in only:
                continue
            await p.js("document.querySelector('textarea').focus()")
            t_type = time.time()
            for ch in msg:                          # type like a person
                await p.send("Input.insertText", text=ch)
                await asyncio.sleep(0.035 + random.random() * 0.03)
            await asyncio.sleep(0.4)
            t_send = time.time()
            for typ in ("keyDown", "keyUp"):
                await p.send("Input.dispatchKeyEvent", type=typ, key="Enter", code="Enter", windowsVirtualKeyCode=13)
            print(f"[{i}] sent: {msg[:60]}", flush=True)
            # wait until the run is over: busy indicator gone and the page text stable for a while
            seen_busy, stable_since, last = False, time.time(), ""
            while True:
                await asyncio.sleep(1.0)
                busy = await p.js(BUSY_JS)
                text = await p.js("document.querySelector('main') ? document.querySelector('main').innerText : document.body.innerText")
                if busy:
                    seen_busy = True
                if text != last:
                    last, stable_since = text, time.time()
                quiet = time.time() - stable_since
                if (not busy and seen_busy and quiet > 4) or (not busy and quiet > 20) or time.time() - t_send > 400:
                    break
            t_done = time.time()
            print(f"[{i}] done in {t_done - t_send:.0f}s", flush=True)
            timeline["events"].append({"i": i, "msg": msg, "type": t_type, "send": t_send, "done": t_done})
            await asyncio.sleep(3.0)
        await asyncio.sleep(2.0)
        stop.set()
        await g
        await p.shot(str(out / "final.png"))
    timeline["end"] = time.time()
    (out / "timeline.json").write_text(json.dumps(timeline, indent=1))


if __name__ == "__main__":
    out = Path(sys.argv[1])
    tok = json.load(open(Path.home() / ".openclaw" / "openclaw.json"))["gateway"]["auth"]["token"]
    session = sys.argv[2] if len(sys.argv) > 2 else "agent:clawmas:demo"
    only = None
    if len(sys.argv) > 3:
        if sys.argv[3].endswith(".json"):            # a different conversation script
            MESSAGES[:] = json.loads(Path(sys.argv[3]).read_text())
        else:
            only = [int(x) for x in sys.argv[3].split(",")]
    asyncio.run(main(out, session, tok, only))
