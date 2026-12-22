"""Director: live control of the Christmas robot room over a small local HTTP API.

The scene's main loop calls Director.pump() once per frame. HTTP requests arrive on a worker thread and are
queued; every USD edit and every render happens on the main (Kit) thread inside pump().

    GET  /status                       -> current state of every robot, the lights and the cameras
    POST /cmd   {"action": ..., ...}    -> see ACTIONS below; returns {"ok": true, ...} or {"ok": false, "error": ...}

Robots have their own clocks, so "stop" freezes a robot mid-pose and "go" continues from there.
"""
from __future__ import annotations

import json
import math
import queue
import threading
import time
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import numpy as np

ROBOTS = {
    "ducks": {"modes": ["walk", "dance", "stop"], "default": "walk",
              "about": "3 Pollen Robotics MicroDucks in Santa hats walking round the tree"},
    "kiwi": {"modes": ["drive", "stop"], "default": "drive",
             "about": "LeKiwi mobile base with a red SO-101 arm, driving round the tree and waving"},
    "wagon": {"modes": ["drive", "stop"], "default": "drive",
              "about": "Seeed reBot B601-RS arm riding a red wagon of presents, holding a gift up"},
    "reachy": {"modes": ["sing", "stop"], "default": "sing",
               "about": "2 Reachy Minis singing on the coffee table, heads nodding on the beat"},
    "owl": {"modes": ["show", "loop", "idle"], "default": "loop",
            "about": "Cosmo Owl (bimanual) at the gift table: 'show' lifts the two presents once, now"},
}
LIGHT_MODES = ["auto", "chase", "twinkle", "breathe", "party", "off"]
CAMERAS = {
    "wide": "the whole room from the doorway", "low": "low angle on the tree", "orbit": "slow circle round the tree",
    "tour": "cinematic tour that cuts between robots", "tree": "the star and the top of the tree",
    "ducks": "follows the MicroDucks", "kiwi": "follows LeKiwi", "wagon": "follows the reBot wagon",
    "owl": "Cosmo Owl at the gift table", "reachy": "the two Reachy Minis on the coffee table",
    "fireplace": "the fireplace, stockings and the greeting painting", "greeting": "close-up of the greeting painting",
}
OWL_SHOW = (15.9, 28.6)        # owl clock window (s) in which it reaches, lifts, shows and puts back the presents
BEAT = 60.0 / 140.0


class Director:
    def __init__(self, S, robots, show, port: int, out_dir: Path, log_path: Path):
        self.S = S                 # the scene module (stage, helpers, constants)
        self.r = robots
        self.show = show
        self.out = out_dir
        (self.out / "clips").mkdir(parents=True, exist_ok=True)
        (self.out / "stills").mkdir(parents=True, exist_ok=True)
        (self.out / "greetings").mkdir(parents=True, exist_ok=True)
        self.log_path = log_path
        self.mode = {k: v["default"] for k, v in ROBOTS.items()}
        self.speed = {k: 1.0 for k in ROBOTS}
        self.clock = {k: 0.0 for k in ROBOTS}
        self.clock["owl"] = 0.0
        self.lights = "auto"
        self.light_clock = 0.0
        self.star_on = True
        self.fire_on = True
        self.greeting = None
        self.view = "wide"
        self.t = 0.0                # global time (dance beat, cameras)
        self.q: queue.Queue = queue.Queue()
        self.busy = None
        self.cam_path = "/World/Cameras/Director"
        S.look_at_camera(self.cam_path, S.MAIN_EYE, S.MAIN_TGT, focal=20.0)
        self.cam = S.UsdGeom.Camera(S.stage.GetPrimAtPath(self.cam_path))
        self.cam_eye = None
        self.cam_tgt = None
        self.focal = 20.0
        bb = S.UsdGeom.BBoxCache(0, ["default", "render"]).ComputeWorldBound(
            S.stage.GetPrimAtPath(robots["cosmo"].path)).ComputeAlignedRange()
        self._owl_c = np.array([(bb.GetMin()[i] + bb.GetMax()[i]) / 2 for i in range(3)])
        self._owl_top = float(bb.GetMax()[2])
        print(f"[clawmas] owl bbox centre {self._owl_c.round(3)} top {self._owl_top:.3f}", flush=True)
        self.port = port
        threading.Thread(target=self._serve, daemon=True).start()

    # ------------------------------------------------------------------ http (worker thread)
    def _serve(self):
        director = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _reply(self, code, obj):
                b = json.dumps(obj, indent=1).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(b)))
                self.end_headers()
                self.wfile.write(b)

            def do_GET(self):
                if self.path.startswith("/status"):
                    self._reply(200, director.submit({"action": "status"}))
                else:
                    self._reply(404, {"ok": False, "error": "GET /status or POST /cmd"})

            def do_POST(self):
                if not self.path.startswith("/cmd"):
                    return self._reply(404, {"ok": False, "error": "POST /cmd"})
                try:
                    n = int(self.headers.get("Content-Length", "0"))
                    cmd = json.loads(self.rfile.read(n) or b"{}")
                except Exception as e:  # noqa: BLE001
                    return self._reply(400, {"ok": False, "error": f"bad json: {e}"})
                self._reply(200, director.submit(cmd))

        srv = ThreadingHTTPServer(("127.0.0.1", self.port), H)
        print(f"[clawmas] director listening on http://127.0.0.1:{self.port}", flush=True)
        srv.serve_forever()

    def submit(self, cmd: dict, timeout=600.0) -> dict:
        ev = threading.Event()
        box = {}
        self.q.put((cmd, ev, box))
        if not ev.wait(timeout):
            return {"ok": False, "error": "timed out waiting for the simulator"}
        return box["res"]

    # ------------------------------------------------------------------ main thread
    def pump(self):
        """Run queued commands. Called once per frame by the scene loop."""
        while True:
            try:
                cmd, ev, box = self.q.get_nowait()
            except queue.Empty:
                return
            t0 = time.time()
            try:
                res = self.run(cmd)
                res.setdefault("ok", True)
            except Exception as e:  # noqa: BLE001
                traceback.print_exc()
                res = {"ok": False, "error": str(e)}
            self._log(cmd, res, time.time() - t0)
            box["res"] = res
            ev.set()

    def _log(self, cmd, res, secs):
        if cmd.get("action") == "status":
            return
        line = {"ts": time.strftime("%Y-%m-%d %H:%M:%S"), "cmd": cmd, "ok": res.get("ok"),
                "secs": round(secs, 2), "file": res.get("file"), "error": res.get("error")}
        with open(self.log_path, "a") as f:
            f.write(json.dumps(line) + "\n")
        print(f"[clawmas] {json.dumps(line)}", flush=True)

    def run(self, c: dict) -> dict:
        a = (c.get("action") or "").lower()
        if a == "status":
            return self.status()
        if a == "robot":
            return self.set_robot(c.get("name", ""), c.get("mode"), c.get("speed"))
        if a == "lights":
            m = (c.get("mode") or "").lower()
            if m not in LIGHT_MODES:
                raise ValueError(f"lights mode must be one of {LIGHT_MODES}")
            self.lights = m
            return {"lights": m}
        if a == "star":
            self.star_on = bool(c.get("on", True))
            return {"star": self.star_on}
        if a == "fire":
            self.fire_on = bool(c.get("on", True))
            return {"fire": self.fire_on}
        if a == "greeting":
            return self.set_greeting(c.get("text", ""), c.get("sub", ""))
        if a == "picture":
            return self.set_picture(c.get("path", ""))
        if a == "camera":
            return self.set_view(c.get("name", "wide"))
        if a == "snapshot":
            return self.snapshot(c.get("camera") or self.view, int(c.get("width", 1280)), int(c.get("height", 720)))
        if a == "clip":
            return self.clip(c.get("camera") or self.view, float(c.get("seconds", 6)),
                             int(c.get("width", 1280)), int(c.get("height", 720)), int(c.get("fps", 30)))
        if a == "preset":
            return self.preset(c.get("name", ""))
        if a == "reset":
            return self.preset("normal")
        raise ValueError("unknown action; use status, robot, lights, star, fire, greeting, camera, snapshot, clip, "
                         "preset, reset")

    # ------------------------------------------------------------------ state
    def status(self):
        return {"robots": {k: {"mode": self.mode[k], "speed": self.speed[k], "modes": v["modes"], "about": v["about"]}
                           for k, v in ROBOTS.items()},
                "lights": {"mode": self.lights, "modes": LIGHT_MODES, "star": self.star_on, "fire": self.fire_on},
                "greeting": self.greeting, "camera": self.view, "cameras": CAMERAS,
                "sim_time": round(self.t, 1), "busy": self.busy}

    def set_robot(self, name, mode, speed):
        name = {"duck": "ducks", "microduck": "ducks", "lekiwi": "kiwi", "rebot": "wagon", "cosmo": "owl",
                "cosmo_owl": "owl", "reachy_mini": "reachy", "reachys": "reachy"}.get(str(name).lower(), str(name).lower())
        if name == "all":
            out = {}
            for k in ROBOTS:
                m = mode if mode in ROBOTS[k]["modes"] else ({"stop": "stop", "go": ROBOTS[k]["default"]}.get(mode))
                if k == "owl" and mode == "stop":
                    m = "idle"
                if m:
                    out[k] = self.set_robot(k, m, speed)[k]
            return out
        if name not in ROBOTS:
            raise ValueError(f"robot must be one of {list(ROBOTS)} or 'all'")
        if mode:
            mode = str(mode).lower()
            if mode == "go":
                mode = ROBOTS[name]["default"]
            if mode not in ROBOTS[name]["modes"]:
                raise ValueError(f"{name} modes: {ROBOTS[name]['modes']}")
            if name == "owl" and mode == "show":
                self.clock["owl"] = OWL_SHOW[0]
            if name == "owl" and mode == "idle":
                self.clock["owl"] = 0.0
            self.mode[name] = mode
        if speed is not None:
            self.speed[name] = float(min(3.0, max(0.1, float(speed))))
        return {name: {"mode": self.mode[name], "speed": self.speed[name]}}

    def preset(self, name):
        name = name.lower()
        if name in ("normal", "reset", "default"):
            for k in ROBOTS:
                self.mode[k] = ROBOTS[k]["default"]
                self.speed[k] = 1.0
            self.lights, self.star_on, self.fire_on = "auto", True, True
        elif name == "party":
            self.mode.update(ducks="dance", kiwi="drive", wagon="drive", reachy="sing", owl="show")
            self.clock["owl"] = OWL_SHOW[0]
            self.lights, self.star_on = "party", True
        elif name in ("silent", "silent night", "sleep"):
            for k in ROBOTS:
                self.mode[k] = "idle" if k == "owl" else "stop"
            self.clock["owl"] = 0.0
            self.lights = "breathe"
        else:
            raise ValueError("presets: normal, party, silent")
        return {"preset": name, **self.status()}

    def set_greeting(self, text, sub=""):
        from PIL import Image, ImageDraw, ImageFont
        text = str(text).strip()[:80]
        sub = str(sub).strip()[:60]
        if not text:
            raise ValueError("greeting text is empty")
        W, H = 1200, 1000
        im = Image.new("RGB", (W, H), (120, 8, 18))
        d = ImageDraw.Draw(im)
        for i in range(0, W, 60):         # soft diagonal stripes, like wrapping paper
            d.line([(i, 0), (i + 400, H)], fill=(134, 14, 26), width=18)
        d.rectangle([28, 28, W - 28, H - 28], outline=(230, 190, 90), width=10)
        d.rectangle([52, 52, W - 52, H - 52], outline=(230, 190, 90), width=3)
        serif = "/usr/share/fonts/truetype/dejavu/DejaVuSerifCondensed-BoldItalic.ttf"
        plain = "/usr/share/fonts/truetype/dejavu/DejaVuSerifCondensed.ttf"
        words, lines, cur = text.split(), [], ""
        size = 150
        while size > 50:
            f = ImageFont.truetype(serif, size)
            lines, cur = [], ""
            for w in words:
                trial = (cur + " " + w).strip()
                if d.textlength(trial, font=f) <= W - 180:
                    cur = trial
                else:
                    lines.append(cur)
                    cur = w
            lines.append(cur)
            if len(lines) * size * 1.15 <= (H - 360 if sub else H - 260):
                break
            size -= 8
        y = (H - len(lines) * size * 1.15 - (130 if sub else 0)) / 2
        for ln in lines:
            x = (W - d.textlength(ln, font=f)) / 2
            d.text((x + 4, y + 5), ln, font=f, fill=(60, 0, 6))
            d.text((x, y), ln, font=f, fill=(250, 222, 140))
            y += size * 1.15
        if sub:
            fs = ImageFont.truetype(plain, 84)
            d.text(((W - d.textlength(sub, font=fs)) / 2, y + 30), sub, font=fs, fill=(245, 245, 235))
        for cx, cy in [(110, 110), (W - 110, 110), (110, H - 110), (W - 110, H - 110)]:   # little gold stars
            pts = [(cx + (34 if k % 2 == 0 else 14) * math.sin(k * math.pi / 5),
                    cy - (34 if k % 2 == 0 else 14) * math.cos(k * math.pi / 5)) for k in range(10)]
            d.polygon(pts, fill=(245, 205, 95))
        p = self.out / "greetings" / f"greeting_{int(time.time() * 1000)}.png"
        im.save(p)
        for tex in ("Tex", "TexGlow"):
            prim = self.S.stage.GetPrimAtPath(f"/World/Looks/Pic_brand_lightbox/{tex}")
            if prim.IsValid():
                prim.GetAttribute("inputs:file").Set(self.S.Sdf.AssetPath(str(p)))
        self.greeting = {"text": text, "sub": sub, "image": str(p)}
        return {"greeting": self.greeting, "file": str(p)}

    def set_picture(self, path):
        """Hang an image (e.g. the tracker's board) on the painting. Only images the room's tools made are allowed."""
        p = Path(path).resolve()
        if p.suffix.lower() not in (".png", ".jpg", ".jpeg") or not p.is_file() or self.out.resolve() not in p.parents:
            raise ValueError(f"picture must be a .png/.jpg inside {self.out}")
        for tex in ("Tex", "TexGlow"):
            prim = self.S.stage.GetPrimAtPath(f"/World/Looks/Pic_brand_lightbox/{tex}")
            if prim.IsValid():
                prim.GetAttribute("inputs:file").Set(self.S.Sdf.AssetPath(str(p)))
        self.greeting = {"picture": str(p)}
        return {"picture": str(p)}

    # ------------------------------------------------------------------ cameras
    def set_view(self, name):
        name = str(name).lower()
        if name not in CAMERAS:
            raise ValueError(f"camera must be one of {list(CAMERAS)}")
        self.view = name
        self.cam_eye = None
        try:   # show it in the GUI viewport too
            from omni.kit.viewport.utility import get_active_viewport
            vp = get_active_viewport()
            if vp is not None:
                vp.camera_path = self.cam_path
        except Exception:  # noqa: BLE001
            pass
        return {"camera": name, "about": CAMERAS[name]}

    def _shot(self, name, t):
        S, r = self.S, self.r
        if name == "wide":
            return S.MAIN_EYE, S.MAIN_TGT, 20.0
        if name == "low":
            return S.LOW_EYE, S.LOW_TGT, 24.0
        if name == "orbit":
            e, g = S.orbit_pose(t)
            return e, g, 20.0
        if name == "tree":
            tx, ty = S.TREE
            return (tx + 0.25, ty - 1.55, 1.55), (tx, ty, 1.75), 28.0
        if name == "ducks":
            if self.mode["ducks"] == "dance":       # dancing in place: a steady wide shot of all three, from the room side
                ps = np.array([d[:2] for d in r["ducks"].pos], float)
                m = ps.mean(axis=0)
                out = (m - np.array(S.TREE)) / max(1e-6, np.linalg.norm(m - np.array(S.TREE)))
                tang = np.array([-out[1], out[0]])
                e = m + out * 1.05 + tang * 0.2
                return (e[0], e[1], 0.42), (m[0], m[1], 0.17), 24.0
            e, g = r["tour"].follow(r["ducks"].pos[1], 0.75, 0.30, 0.14, ahead=0.6)
            return e, g, 24.0
        if name == "kiwi":
            e, g = r["tour"].follow(r["kiwi"].pos, 0.25, 0.6, 0.22, ahead=3.6)
            return e, g, 24.0
        if name == "wagon":
            e, g = r["tour"].follow(r["wagon"].pos, 1.15, 0.85, 0.45, ahead=0.5)
            return e, g, 24.0
        if name == "owl":                          # framed on the owl + gift table bbox, measured at start (home pose)
            c, top, f = self._owl_c, self._owl_top, S.COSMO_FACING
            fwd = np.array([math.cos(f), math.sin(f)])
            side = np.array([-fwd[1], fwd[0]])
            e = c[:2] + fwd * 1.45 + side * 0.25
            return (e[0], e[1], top + 0.1), (c[0], c[1], top - 0.35), 24.0
        if name == "reachy":
            cx, cy = S.TABLE
            return (cx + 0.95, cy - 0.85, 0.85), (cx + 0.1, cy - 0.3, 0.55), 28.0
        if name in ("fireplace", "greeting"):
            y_wall = S.ROOM_Y[1]
            if name == "fireplace":
                return (S.FX + 0.35, 0.55, 1.25), (S.FX, y_wall, 1.1), 20.0
            return (S.FX, y_wall - 1.6, 1.86), (S.FX, y_wall, 1.86), 30.0
        raise ValueError(name)

    def update_camera(self, dt):
        if self.view == "tour":
            self.r["tour"].update(self.t, dt, self.cam)
            return
        e, g, f = self._shot(self.view, self.t)
        follow = self.view in ("kiwi", "wagon") or (self.view == "ducks" and self.mode["ducks"] != "dance")
        e = self.S.Tour.safe(e) if follow else np.array(e, float)
        g = np.array(g, float)
        if self.cam_eye is None or not follow:
            self.cam_eye, self.cam_tgt = e, g
        else:
            a = 1.0 - math.exp(-dt / 0.35)
            self.cam_eye = self.cam_eye + a * (e - self.cam_eye)
            self.cam_tgt = self.cam_tgt + a * (g - self.cam_tgt)
        if f != self.focal:
            self.cam.GetFocalLengthAttr().Set(float(f))
            self.focal = f
        self.S.set_look(self.cam, self.cam_eye, self.cam_tgt)

    # ------------------------------------------------------------------ time
    def tick(self, dt):
        """Advance the clocks and animate every robot for this frame."""
        self.t += dt
        r = self.r
        for k in ROBOTS:
            if self.mode[k] not in ("stop", "idle", "dance"):
                self.clock[k] += dt * self.speed[k]
        if self.mode["owl"] == "show" and self.clock["owl"] >= OWL_SHOW[1]:
            self.mode["owl"], self.clock["owl"] = "idle", 0.0
        dance = self.mode["ducks"] == "dance"
        r["ducks"].update(self.clock["ducks"], dance=self.t if dance else None)
        r["kiwi"].update(self.clock["kiwi"], dt * self.speed["kiwi"] if self.mode["kiwi"] == "drive" else 0.0)
        r["wagon"].update(self.clock["wagon"], dt * self.speed["wagon"] if self.mode["wagon"] == "drive" else 0.0)
        for m in r["reachy"]:
            m.update(self.clock["reachy"])
        r["cosmo"].update(self.clock["owl"])
        self.light_clock += dt
        self.show.update(self.light_clock, mode=self.lights, star=self.star_on, fire=self.fire_on)
        self.update_camera(dt)

    # ------------------------------------------------------------------ rendering
    def _render_product(self, w, h):
        rep = self.S.rep
        rp = rep.create.render_product(self.cam_path, (w, h))
        an = rep.AnnotatorRegistry.get_annotator("rgb")
        an.attach([rp])
        return rp, an

    def _release(self, rp, an):
        try:
            an.detach()
            rp.destroy()
        except Exception:  # noqa: BLE001
            pass

    def snapshot(self, cam, w, h):
        from PIL import Image
        prev = self.view
        self.set_view(cam)
        if cam == "owl" and self.mode["owl"] == "show":     # a still of the routine: catch it holding the presents up
            self.clock["owl"] = 21.8
            self.tick(0.0)
        self.update_camera(0.0)
        rp, an = self._render_product(w, h)
        try:
            for _ in range(24):
                self.S.rep.orchestrator.step(rt_subframes=4, delta_time=0.0, pause_timeline=False)
            p = self.out / "stills" / f"{cam}_{time.strftime('%H%M%S')}.jpg"
            Image.fromarray(np.ascontiguousarray(an.get_data()[..., :3])).save(p, quality=92)
        finally:
            self._release(rp, an)
        self.set_view(prev) if prev != cam else None
        return {"file": str(p), "camera": cam}

    def _clear_stage(self, seconds):
        """Before a dance clip: the wagon and LeKiwi circle outside the ducks, so either could drive between the
        camera and the dancers. If one would cross the shot during the clip, move it along its own path (the cut to
        the ducks camera hides the jump) so that it starts just past the ducks, driving away."""
        ps = np.array([d[:2] for d in self.r["ducks"].pos], float)
        m = ps.mean(axis=0) - np.array(self.S.TREE)
        th = math.atan2(m[1], m[0])
        # both drive clockwise: angle(t) = a0 - w t  (see ReBotWagon.update / LeKiwi.update)
        for k, w, a_of in (("wagon", 0.07, lambda t: -0.07 * t - 0.4), ("kiwi", 0.085, lambda t: -0.085 * t + 2.6)):
            if self.mode[k] != "drive":
                continue
            a0 = a_of(self.clock[k])
            sweep = w * self.speed[k] * (seconds + 1.0)
            # does the arc [a0 - sweep, a0] come within 0.75 rad of the ducks' direction?
            d0 = (a0 - th + math.pi) % (2 * math.pi) - math.pi        # signed angle from ducks to robot
            if -0.75 - 0.0 < d0 < 0.75 + sweep:
                target = th - 0.8                                      # just past the ducks, moving away
                c = (a_of(0.0) - target) / w
                self.clock[k] = c % (2 * math.pi / w)

    def clip(self, cam, seconds, w, h, fps):
        import subprocess
        seconds = float(min(20.0, max(1.0, seconds)))
        prev = self.view
        self.set_view(cam)
        if cam == "owl" and self.mode["owl"] == "show":     # film the whole present routine from its start
            self.clock["owl"] = OWL_SHOW[0]
        if cam == "ducks" and self.mode["ducks"] == "dance":
            self._clear_stage(seconds)
        rp, an = self._render_product(w, h)
        p = self.out / "clips" / f"{cam}_{time.strftime('%H%M%S')}.mp4"
        proc = subprocess.Popen(
            ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}",
             "-r", str(fps), "-i", "-", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
             "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(p)], stdin=subprocess.PIPE)
        self.busy = f"recording {cam} {seconds:.0f}s"
        n, dt, t0 = int(round(seconds * fps)), 1.0 / fps, time.time()
        try:
            self.tick(0.0)
            for _ in range(6):   # settle the RTX accumulation on the first frame
                self.S.rep.orchestrator.step(rt_subframes=2, delta_time=0.0, pause_timeline=False)
            for _ in range(n):
                self.tick(dt)
                self.S.rep.orchestrator.step(rt_subframes=2, delta_time=0.0, pause_timeline=False)
                d = an.get_data()
                if d is not None and d.size:
                    proc.stdin.write(np.ascontiguousarray(d[..., :3]).tobytes())
        finally:
            proc.stdin.close()
            proc.wait()
            self._release(rp, an)
            self.busy = None
        self.set_view(prev) if prev != cam else None
        return {"file": str(p), "camera": cam, "seconds": seconds, "render_secs": round(time.time() - t0, 1)}
