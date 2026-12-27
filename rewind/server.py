"""Local web server for the timeline. Listens on 127.0.0.1 only."""
import json
import math
import os
import re
import secrets
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from . import desktop, visual

WEB = Path(__file__).parent / "web"
LOCAL_HOST = re.compile(r"(127\.0\.0\.1|localhost)(:[0-9]{1,5})?", re.I)
EXTENSIONS = ("chrome-extension://", "moz-extension://", "safari-web-extension://")


RECENT = 150  # seconds; the extension reports at least once a minute
MAX_BROWSERS = 32
NO_INCOGNITO = ("Recording is paused while this browser is open: the Rewind extension "
                "cannot see incognito windows. Turn on 'Allow in Incognito' for it.")


def private_dir(folder: Path) -> Path:
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    folder.chmod(0o700)  # it may predate this, with wider permissions
    return folder


def token_for(data_dir: Path) -> str:
    path = private_dir(Path(data_dir)) / "token"
    if path.exists():
        path.chmod(0o600)
        token = path.read_text().strip()
        if token:  # an empty token would let anyone in
            return token
    token = secrets.token_urlsafe(24)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as out:
        out.write(token)
    return token


def safe_url(url) -> bool:
    try:
        if not isinstance(url, str):
            return False
        parts = urlparse(url)
        # "http:page" has no host; a browser would resolve it against our own page.
        return parts.scheme in ("http", "https") and bool(parts.netloc)
    except ValueError:
        return False


def resume_plan(meta: dict) -> dict:
    """What Resume would open. A damaged or odd field is skipped, not an error."""
    def items(key):
        value = meta.get(key)
        return value if isinstance(value, list) else []

    return {"urls": [t["url"] for t in items("tabs")
                     if isinstance(t, dict) and safe_url(t.get("url"))],
            "files": [f for f in items("files") if isinstance(f, str)],
            "folders": [f for f in items("folders") if isinstance(f, str)]}


def parse_id(value):
    """A moment id from a query string or JSON body, or None if it is not one."""
    if isinstance(value, str) and value.isascii() and value.isdigit() and len(value) <= 18:
        value = int(value)
    if type(value) is int and 0 < value < 2 ** 63:
        return value
    return None


def clean_report(body: dict):
    """Validate one /api/tabs body. Returns (browser id, state) or raises ValueError."""
    ident = body.get("id", "")
    if type(ident) not in (str, int) or len(str(ident)) > 100:
        raise ValueError("bad id")
    flags = {}
    for name, default in (("private", False), ("focused", True), ("incognito_allowed", True)):
        flags[name] = body.get(name, default)
        if type(flags[name]) is not bool:
            raise ValueError(f"bad {name}")
    tabs = body.get("tabs", [])
    if not isinstance(tabs, list):
        raise ValueError("bad tabs")
    urls = [] if flags["private"] else [
        {"url": t["url"], "title": str(t.get("title") or ""), "active": bool(t.get("active"))}
        for t in tabs if isinstance(t, dict) and safe_url(t.get("url"))][:40]
    return str(ident), {**flags, "urls": urls}


class Browsers:
    """What each reporting browser last said, combined onto the recorder."""

    def __init__(self, recorder):
        self.recorder = recorder
        self.lock = threading.Lock()
        self.states = {}  # browser id -> state
        self.timer = None

    def report(self, ident: str, state: dict) -> bool:
        with self.lock:
            now = time.time()
            old = self.states.get(ident)
            if old is None and len(self.states) >= MAX_BROWSERS:
                self._prune(now)
                if len(self.states) >= MAX_BROWSERS:
                    return False
            focused_at = now if state["focused"] else (old or {}).get("focused_at", 0)
            self.states[ident] = {**state, "seen": now, "focused_at": focused_at}
            self._apply()
            return True

    def _prune(self, now):
        self.states = {k: v for k, v in self.states.items() if now - v["seen"] < RECENT}

    def _apply(self):
        now = time.time()
        self._prune(now)
        states = sorted(self.states.values(), key=lambda v: v["focused_at"], reverse=True)
        private = any(v["private"] and now - v["focused_at"] < RECENT for v in states)
        blind = any(not v["incognito_allowed"] for v in states)
        self.recorder.private_tab = private or blind
        if blind:
            self.recorder.error = NO_INCOGNITO
        elif self.recorder.error == NO_INCOGNITO:
            self.recorder.error = ""
        # Only the most recently focused browser can have the active tab.
        urls = [t if i == 0 else {**t, "active": False}
                for i, v in enumerate(states) for t in v["urls"]]
        self.recorder.tabs = {"ts": max((v["seen"] for v in states), default=0),
                              "urls": urls[:40]}
        self._schedule(now)

    def _schedule(self, now):
        """Recheck when something expires, so a closed browser does not block forever."""
        self.cancel()
        ends = [t + RECENT for v in self.states.values()
                for t in (v["seen"], v["focused_at"]) if t + RECENT > now]
        if ends:
            self.timer = threading.Timer(min(ends) - now + 0.1, self.expire)
            self.timer.daemon = True
            self.timer.start()

    def expire(self):
        with self.lock:
            self._apply()

    def cancel(self):
        if self.timer:
            self.timer.cancel()
            self.timer = None


class Server(ThreadingHTTPServer):
    # Another process must never be able to share the port and receive our requests.
    allow_reuse_address = False
    allow_reuse_port = False
    browsers = None

    def server_bind(self):
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):  # Windows
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()

    def server_close(self):
        if self.browsers:
            self.browsers.cancel()
        super().server_close()


def make_server(store, recorder, cfg, port=None):
    token = token_for(store.dir)
    port = cfg["port"] if port is None else port
    browsers = Browsers(recorder)

    class Handler(BaseHTTPRequestHandler):
        timeout = 10  # a short body with a long Content-Length must not hang a thread

        def log_message(self, *args):
            pass

        def reply(self, data, kind="application/json", code=200):
            body = data if isinstance(data, bytes) else json.dumps(data).encode()
            self.send_response(code)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.end_headers()
            self.wfile.write(body)

        def local_host(self):
            return bool(LOCAL_HOST.fullmatch(self.headers.get("Host", "")))

        def local_origin(self):
            """No Origin (not a web page), our own page, or a browser extension."""
            origin = self.headers.get("Origin")
            return (origin is None or origin.startswith(EXTENSIONS)
                    or origin.lower() == "http://" + self.headers.get("Host", "").lower())

        def allowed(self, query):
            # The Host check blocks DNS rebinding; the token blocks other sites.
            given = self.headers.get("X-Token") or query.get("token", [""])[0]
            return (self.local_host() and self.local_origin()
                    and secrets.compare_digest(given.encode(), token.encode()))

        def guarded(self, handle):
            try:
                handle()
            except (ConnectionError, TimeoutError):
                self.close_connection = True  # the client went away
            except Exception as exc:
                self.reply({"error": f"{type(exc).__name__}: {exc}"}, code=500)

        def do_GET(self):
            self.guarded(self.get)

        def do_POST(self):
            self.guarded(self.post)

        def get(self):
            try:
                url = urlparse(self.path)
            except ValueError:
                return self.reply({"error": "bad request"}, code=400)
            query = parse_qs(url.query)
            if url.path == "/theme.css" and self.local_host():
                theme = store.dir / "theme.css"
                return self.reply(theme.read_bytes() if theme.exists() else b"", "text/css")
            if url.path == "/":
                return self.reply((WEB / "index.html").read_bytes(), "text/html; charset=utf-8")
            if not self.allowed(query):
                return self.reply({"error": "forbidden"}, code=403)
            arg = query.get("q", [""])[0]
            if url.path == "/api/state":
                return self.reply({"paused": recorder.paused, "error": recorder.error,
                                   "private": getattr(recorder, "private_tab", False),
                                   "moments": store.timeline()})
            if url.path == "/api/search":
                if query.get("visual"):
                    try:
                        return self.reply(visual.search(store, arg, store.dir / "models"))
                    except Exception as exc:
                        return self.reply({"error": str(exc)}, code=500)
                return self.reply(store.search(arg))
            if url.path in ("/api/moment", "/api/image"):
                ident = parse_id(query.get("id", [""])[0])
                if ident is None:
                    return self.reply({"error": "bad id"}, code=400)
                if url.path == "/api/image":
                    image = store.image(ident)
                    if image:
                        return self.reply(image, "image/jpeg")
                else:
                    meta = store.meta(ident)
                    if meta:
                        return self.reply({**meta, "resume": resume_plan(meta)})
            return self.reply({"error": "not found"}, code=404)

        def post(self):
            try:
                url = urlparse(self.path)
            except ValueError:
                return self.reply({"error": "bad request"}, code=400)
            given = self.headers.get("Content-Length", "0").strip()
            # int() alone would also take "+5" and "1_0". Chunked bodies are not read.
            if not re.fullmatch(r"[0-9]{1,18}", given) or "Transfer-Encoding" in self.headers:
                return self.reply({"error": "bad request"}, code=400)
            length = int(given)
            if length > 1_000_000:
                return self.reply({"error": "too large"}, code=413)
            raw = self.rfile.read(length)  # read first, so error replies are not reset
            if len(raw) != length:  # cut off: an empty body must not toggle anything
                return self.reply({"error": "bad request"}, code=400)
            if not self.allowed(parse_qs(url.query)):
                return self.reply({"error": "forbidden"}, code=403)
            try:
                body = json.loads(raw or b"{}")
            except (ValueError, RecursionError):
                return self.reply({"error": "bad json"}, code=400)
            if not isinstance(body, dict):
                return self.reply({"error": "body must be an object"}, code=400)
            if url.path == "/api/pause":
                return self.reply({"paused": recorder.toggle()})
            if url.path == "/api/tabs":
                try:
                    ident, state = clean_report(body)
                except ValueError as exc:
                    return self.reply({"error": str(exc)}, code=400)
                if not browsers.report(ident, state):
                    return self.reply({"error": "too many browsers"}, code=429)
                return self.reply({"ok": True})
            if url.path == "/api/forget":
                minutes = body.get("minutes")
                # "not minutes > 0" also rejects NaN
                if type(minutes) not in (int, float) or not minutes > 0 or minutes == math.inf:
                    return self.reply({"error": "minutes must be a positive number"}, code=400)
                # 0 means everything, including orphaned images and damaged rows.
                since = 0 if minutes >= 10_000_000 else time.time() - minutes * 60
                return self.reply({"deleted": store.delete(since=since)})
            if url.path == "/api/resume":
                ident = parse_id(body.get("id"))
                if ident is None:
                    return self.reply({"error": "bad id"}, code=400)
                meta = store.meta(ident)
                if not meta:
                    return self.reply({"error": "not found"}, code=404)
                plan = resume_plan(meta)  # only what was recorded, never client paths
                done = []
                for path in dict.fromkeys(plan["files"] + plan["folders"]):
                    try:
                        # "" or "name" would mean something in our own folder.
                        if os.path.isabs(path) and desktop.open_path(path):
                            done.append(path)
                    except (OSError, ValueError):
                        pass  # one bad file must not stop the rest
                return self.reply({"opened": done, "urls": plan["urls"]})
            return self.reply({"error": "not found"}, code=404)

    server = Server(("127.0.0.1", port), Handler)
    server.browsers = browsers
    return server
