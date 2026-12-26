"""Local web server for the timeline. Listens on 127.0.0.1 only."""
import json
import secrets
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from . import desktop, visual

WEB = Path(__file__).parent / "web"


def token_for(data_dir: Path) -> str:
    path = data_dir / "token"
    if not path.exists():
        path.write_text(secrets.token_urlsafe(24))
        path.chmod(0o600)
    return path.read_text().strip()


def safe_url(url: str) -> bool:
    return urlparse(url).scheme in ("http", "https")


def resume_plan(meta: dict) -> dict:
    return {"urls": [t["url"] for t in meta.get("tabs", []) if safe_url(t.get("url", ""))],
            "files": meta.get("files", []), "folders": meta.get("folders", [])}


def make_server(store, recorder, cfg, port=None):
    token = token_for(store.dir)
    port = cfg["port"] if port is None else port

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def reply(self, data, kind="application/json", code=200):
            body = data if isinstance(data, bytes) else json.dumps(data).encode()
            self.send_response(code)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.end_headers()
            self.wfile.write(body)

        def allowed(self, query):
            # The Host check blocks DNS rebinding; the token blocks other sites.
            host = self.headers.get("Host", "").split(":")[0]
            given = self.headers.get("X-Token") or query.get("token", [""])[0]
            return host in ("127.0.0.1", "localhost") and secrets.compare_digest(given, token)

        def do_GET(self):
            url = urlparse(self.path)
            query = parse_qs(url.query)
            if url.path == "/":
                return self.reply((WEB / "index.html").read_bytes(), "text/html; charset=utf-8")
            if not self.allowed(query):
                return self.reply({"error": "forbidden"}, code=403)
            arg = query.get("q", [""])[0]
            if url.path == "/api/state":
                return self.reply({"paused": recorder.paused, "error": recorder.error,
                                   "moments": store.timeline()})
            if url.path == "/api/search":
                if query.get("visual"):
                    try:
                        return self.reply(visual.search(store, arg, store.dir / "models"))
                    except Exception as exc:
                        return self.reply({"error": str(exc)}, code=500)
                return self.reply(store.search(arg))
            if url.path in ("/api/moment", "/api/image"):
                ident = query.get("id", [""])[0]
                if ident.isdigit():
                    if url.path == "/api/image":
                        image = store.image(int(ident))
                        if image:
                            return self.reply(image, "image/jpeg")
                    elif store.meta(int(ident)):
                        meta = store.meta(int(ident))
                        return self.reply({**meta, "resume": resume_plan(meta)})
            return self.reply({"error": "not found"}, code=404)

        def do_POST(self):
            url = urlparse(self.path)
            if not self.allowed(parse_qs(url.query)):
                return self.reply({"error": "forbidden"}, code=403)
            length = int(self.headers.get("Content-Length") or 0)
            if length > 1_000_000:
                return self.reply({"error": "too large"}, code=413)
            try:
                body = json.loads(self.rfile.read(length) or b"{}")
            except ValueError:
                return self.reply({"error": "bad json"}, code=400)
            if url.path == "/api/pause":
                return self.reply({"paused": recorder.toggle()})
            if url.path == "/api/tabs":
                recorder.private_tab = bool(body.get("private"))
                recorder.tabs = {"ts": time.time(), "urls": [
                    t for t in body.get("tabs", []) if safe_url(t.get("url", ""))][:40]}
                return self.reply({"ok": True})
            if url.path == "/api/forget":
                since = time.time() - float(body.get("minutes", 0)) * 60
                return self.reply({"deleted": store.delete(since=since)})
            if url.path == "/api/resume":
                meta = store.meta(int(body.get("id", 0)))
                if not meta:
                    return self.reply({"error": "not found"}, code=404)
                plan = resume_plan(meta)  # only what was recorded, never client paths
                done = [p for p in plan["files"] + plan["folders"] if desktop.open_path(p)]
                return self.reply({"opened": done, "urls": plan["urls"]})
            return self.reply({"error": "not found"}, code=404)

    return ThreadingHTTPServer(("127.0.0.1", port), Handler)
