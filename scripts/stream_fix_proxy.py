#!/usr/bin/env python3
"""Tiny OpenAI-compatible proxy that cleans Nemotron's streamed replies for chat apps.

Nemotron 3.5 (via Nebius) sends the last reasoning token ("." in `reasoning_content`) in the same delta as the first
word of its visible answer. OpenClaw treats that as a thinking block between two text blocks and joins
them with a newline, so "Added all three" reaches WhatsApp as "Added\\nall three" and a "MEDIA:/path" line breaks
into "ME\\nDIA:/path". From the delta that starts the visible text on, this proxy drops reasoning fields, so the
reply arrives as one piece. Everything else (auth header, tools, non-streaming calls) passes through untouched.

    python3 stream_fix_proxy.py [--port 8793] [--upstream https://api.tokenfactory.nebius.com/v1]
"""
from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ap = argparse.ArgumentParser()
ap.add_argument("--port", type=int, default=8793)
ap.add_argument("--upstream", default="https://api.tokenfactory.nebius.com/v1")
ap.add_argument("--debug", action="store_true")
ARGS = ap.parse_args()
HOP = {"host", "content-length", "connection", "accept-encoding", "transfer-encoding", "keep-alive"}


class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"     # stream until close; no chunked encoding needed

    def log_message(self, *a):
        pass

    def _forward(self):
        n = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(n) if n else None
        path = self.path[3:] if self.path.startswith("/v1") else self.path
        req = urllib.request.Request(ARGS.upstream.rstrip("/") + path, data=body, method=self.command,
                                     headers={k: v for k, v in self.headers.items() if k.lower() not in HOP})
        try:
            up = urllib.request.urlopen(req, timeout=600)
        except urllib.error.HTTPError as e:
            up = e
        except Exception as e:  # noqa: BLE001
            msg = json.dumps({"error": {"message": f"proxy: {e}"}}).encode()
            self.send_response(502)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(msg)
            return
        self.send_response(up.status if hasattr(up, "status") else up.code)
        for k, v in up.headers.items():
            if k.lower() not in HOP:
                self.send_header(k, v)
        self.end_headers()
        if "text/event-stream" not in (up.headers.get("Content-Type") or ""):
            self.wfile.write(up.read())
            return
        started = set()                 # choice indexes whose visible content has begun
        dropped = 0
        shape = []                      # debug: sequence of delta field names (no content)
        while True:
            line = up.readline()
            if not line:
                break
            if line.startswith(b"data: ") and not line.startswith(b"data: [DONE]"):
                try:
                    ev = json.loads(line[6:])
                    changed = False
                    for ch in ev.get("choices") or []:
                        d = ch.get("delta") or {}
                        i = ch.get("index", 0)
                        ks = "+".join(sorted(k for k, v in d.items() if v not in (None, "", []) and k != "role"))
                        if ks and (not shape or shape[-1][0] != ks):
                            shape.append([ks, 0])
                        if ks:
                            shape[-1][1] += 1
                        if d.get("content"):
                            started.add(i)
                        if i in started:            # incl. the delta that carries the first visible word
                            for k in ("reasoning_content", "reasoning"):
                                if d.get(k):
                                    d.pop(k)
                                    changed = True
                                    dropped += 1
                    if changed:
                        line = b"data: " + json.dumps(ev, ensure_ascii=False).encode() + b"\n"
                except ValueError:
                    pass
            try:
                self.wfile.write(line)
                self.wfile.flush()
            except BrokenPipeError:
                return
        if dropped or "--debug" in sys.argv:
            print(f"[stream-fix] dropped {dropped} stray reasoning delta(s); shape {shape}", flush=True)

    do_POST = _forward
    do_GET = _forward


if __name__ == "__main__":
    srv = ThreadingHTTPServer(("127.0.0.1", ARGS.port), H)
    print(f"[stream-fix] 127.0.0.1:{ARGS.port} -> {ARGS.upstream}", flush=True)
    sys.stdout.flush()
    srv.serve_forever()
