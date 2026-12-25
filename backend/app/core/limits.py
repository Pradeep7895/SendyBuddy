"""Single-worker sliding windows and a bounded HTTP request body."""
from collections import deque
from threading import Lock
from time import monotonic
from math import ceil

from fastapi import HTTPException
from starlette.responses import JSONResponse


class SlidingWindows:
    def __init__(self):
        self.lock = Lock()
        self.entries = {}

    def clear(self):
        with self.lock:
            self.entries.clear()

    def retry_after(self, key, maximum):
        with self.lock:
            now = monotonic()
            if len(self.entries) >= 4096:
                self.entries = {k: q for k, q in self.entries.items() if q[-1] > now - 60}
                if key not in self.entries and len(self.entries) >= 4096:
                    return 60
            hits = self.entries.setdefault(key, deque())
            while hits and hits[0] <= now - 60:
                hits.popleft()
            if len(hits) >= maximum:
                return max(1, ceil(hits[0] + 60 - now))
            hits.append(now)
            return 0


limiter = SlidingWindows()


def check_budget(request, subject):
    path = request.scope["route"].path
    if path in ("/api/process", "/api/compose"):
        group, limit = "ai", 12
    elif path == "/api/send" or path.endswith("/approve"):
        group, limit = "delivery", 10
    elif request.method != "GET":
        group, limit = "write", 30
    else:
        group, limit = "read", 90
    delay = limiter.retry_after((group, subject), limit)
    if delay:
        raise HTTPException(429, "Too many requests.", headers={"Retry-After": str(delay)})


class RequestLimits:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        path = scope["path"].rstrip("/")
        login = path in ("/auth/url", "/auth/callback", "/oauth2callback")
        host = (scope.get("client") or ("unknown",))[0]
        delay = limiter.retry_after(("login" if login else "host", host), 20 if login else 240)
        if delay:
            return await JSONResponse({"detail": "Too many requests."}, 429,
                                      headers={"Retry-After": str(delay)})(scope, receive, send)

        maximum = 16 * 1024**2 if path == "/api/send" else 1024**2
        length = dict(scope["headers"]).get(b"content-length", b"0")
        rejected = JSONResponse({"detail": "Request too large."}, 413)
        if not length.isdigit() or len(length) > 10 or int(length) > maximum:
            return await rejected(scope, receive, send)

        # Count streamed bodies too. Never pass a partial payload to a handler.
        data = bytearray()
        while True:
            event = await receive()
            if event["type"] == "http.disconnect":
                return
            data.extend(event.get("body", b""))
            if len(data) > maximum:
                return await rejected(scope, receive, send)
            if not event.get("more_body"):
                break

        async def replay():
            nonlocal data
            if data is None:
                return await receive()
            body, data = bytes(data), None
            return {"type": "http.request", "body": body}

        await self.app(scope, replay, send)
