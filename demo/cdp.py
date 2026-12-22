"""Minimal Chrome DevTools Protocol client (websockets only), used to record the demo of the Control UI chat."""
from __future__ import annotations

import asyncio
import base64
import itertools
import json
import urllib.request

import websockets

PORT = 9333


def page_ws():
    tabs = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{PORT}/json").read())
    pages = [t for t in tabs if t["type"] == "page"]
    if not pages:
        urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{PORT}/json/new?about:blank", method="PUT"))
        return page_ws()
    return pages[0]["webSocketDebuggerUrl"]


class Page:
    def __init__(self):
        self.ids = itertools.count(1)
        self.pending: dict[int, asyncio.Future] = {}
        self.handlers = {}

    async def __aenter__(self):
        self.ws = await websockets.connect(page_ws(), max_size=64 * 1024 * 1024)
        self.reader = asyncio.create_task(self._read())
        return self

    async def __aexit__(self, *a):
        self.reader.cancel()
        await self.ws.close()

    async def _read(self):
        async for msg in self.ws:
            m = json.loads(msg)
            if "id" in m and m["id"] in self.pending:
                self.pending.pop(m["id"]).set_result(m)
            elif "method" in m and m["method"] in self.handlers:
                await self.handlers[m["method"]](m["params"])

    async def send(self, method, **params):
        i = next(self.ids)
        fut = asyncio.get_event_loop().create_future()
        self.pending[i] = fut
        await self.ws.send(json.dumps({"id": i, "method": method, "params": params}))
        r = await asyncio.wait_for(fut, 60)
        if "error" in r:
            raise RuntimeError(f"{method}: {r['error']}")
        return r.get("result", {})

    async def js(self, expr):
        r = await self.send("Runtime.evaluate", expression=expr, returnByValue=True, awaitPromise=True)
        return r.get("result", {}).get("value")

    async def shot(self, path):
        r = await self.send("Page.captureScreenshot", format="png")
        open(path, "wb").write(base64.b64decode(r["data"]))
