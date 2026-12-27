"""The local HTTP API, over real requests, with a fake recorder and store."""
import json
import os
import socket
import threading

import pytest

from rewind import config, desktop
from rewind.server import make_server, resume_plan, token_for


class FakeRecorder:
    def __init__(self):
        self.paused, self.error, self.private_tab = False, "", False
        self.tabs = {"ts": 0, "urls": []}

    def toggle(self):
        self.paused = not self.paused
        return self.paused


class FakeStore:
    def __init__(self, folder):
        self.dir = folder
        self.metas, self.deleted = {}, []

    def meta(self, ident):
        return self.metas.get(ident)

    def image(self, ident):
        return b"jpeg" if ident in self.metas else None

    def timeline(self):
        return [(i, 100) for i in self.metas]

    def search(self, query):
        return []

    def delete(self, since=0):
        self.deleted.append(since)
        return 0


class Api:
    def __init__(self, server, store, recorder):
        self.port, self.store, self.recorder = server.server_port, store, recorder
        self.token = token_for(store.dir)

    def raw(self, data: bytes) -> bytes:
        with socket.create_connection(("127.0.0.1", self.port), timeout=5) as sock:
            sock.sendall(data)
            sock.shutdown(socket.SHUT_WR)
            out = b""
            while True:
                chunk = sock.recv(65536)
                if not chunk:
                    return out
                out += chunk

    def call(self, method, path, body=b"", headers=None, length=True):
        """Return (status, headers, body). A header set to None is left out."""
        if not isinstance(body, bytes):
            body = json.dumps(body).encode()
        sent = {"Host": f"127.0.0.1:{self.port}", "X-Token": self.token}
        if length:
            sent["Content-Length"] = str(len(body))
        sent.update(headers or {})
        head = f"{method} {path} HTTP/1.1\r\n" + "".join(
            f"{k}: {v}\r\n" for k, v in sent.items() if v is not None)
        reply = self.raw(head.encode("latin-1") + b"\r\n" + body)
        top, _, content = reply.partition(b"\r\n\r\n")
        lines = top.decode("latin-1").split("\r\n")
        return (int(lines[0].split()[1]),
                dict(line.split(": ", 1) for line in lines[1:]), content)


@pytest.fixture
def api(tmp_path):
    store, recorder = FakeStore(tmp_path), FakeRecorder()
    server = make_server(store, recorder, dict(config.DEFAULTS), port=0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield Api(server, store, recorder)
    server.shutdown()
    server.server_close()


@pytest.fixture
def opened(monkeypatch):
    paths = []
    monkeypatch.setattr(desktop, "open_path", lambda p: paths.append(p) or True)
    return paths


def test_token(api):
    assert api.call("GET", "/api/state", headers={"X-Token": None})[0] == 403
    assert api.call("GET", "/api/state", headers={"X-Token": "wrong"})[0] == 403
    assert api.call("GET", "/api/state", headers={"X-Token": "\xe9"})[0] == 403
    assert api.call("GET", "/api/state?token=%C3%A9", headers={"X-Token": None})[0] == 403
    assert api.call("GET", f"/api/state?token={api.token}", headers={"X-Token": None})[0] == 200
    assert api.call("POST", "/api/pause", headers={"X-Token": None})[0] == 403
    assert not api.recorder.paused


@pytest.mark.parametrize("host", [None, "", "evil.example", "127.0.0.1.evil.example",
                                  "127.0.0.1:evil.example", "localhost:80@evil"])
def test_bad_host(api, host):
    assert api.call("GET", "/api/state", headers={"Host": host})[0] == 403


@pytest.mark.parametrize("origin", ["https://evil.example", "null",
                                    "http://127.0.0.1:1", "http://localhost.evil.example"])
def test_other_sites_are_refused_even_with_the_token(api, origin):
    assert api.call("POST", "/api/pause", headers={"Origin": origin})[0] == 403
    assert not api.recorder.paused


def test_own_page_and_extension_origins(api):
    for host in (f"127.0.0.1:{api.port}", f"localhost:{api.port}"):
        headers = {"Host": host, "Origin": "http://" + host}
        assert api.call("POST", "/api/pause", headers=headers)[0] == 200
    for origin in ("chrome-extension://abcdef", "moz-extension://1234"):
        status = api.call("POST", "/api/tabs", {"id": "a", "tabs": []}, {"Origin": origin})[0]
        assert status == 200


def test_reply_headers(api):
    status, headers, _ = api.call("GET", "/", headers={"X-Token": None})
    assert status == 200
    assert headers["X-Frame-Options"] == "DENY"
    assert headers["X-Content-Type-Options"] == "nosniff"
    assert "Access-Control-Allow-Origin" not in headers


@pytest.mark.parametrize("length", ["abc", "-1", "+2", "1_0", "9" * 30])
def test_bad_content_length(api, length):
    status = api.call("POST", "/api/pause", b"{}", {"Content-Length": length}, length=False)[0]
    assert status == 400 and not api.recorder.paused


def test_cut_off_or_chunked_body_does_nothing(api):
    assert api.call("POST", "/api/pause", headers={"Content-Length": "50"})[0] == 400
    chunked = {"Transfer-Encoding": "chunked"}
    assert api.call("POST", "/api/pause", b"0\r\n\r\n", chunked, length=False)[0] == 400
    assert not api.recorder.paused


def test_malformed_requests(api):
    assert api.call("GET", "//[")[0] in (400, 403, 404)
    assert api.call("POST", "//[")[0] in (400, 403, 404)
    assert api.call("GET", "/api/nothing")[0] == 404
    assert api.call("POST", "/api/nothing")[0] == 404
    for body in (b"\xff\xfe\x00", b"[1]", b"{", b'"text"'):
        assert api.call("POST", "/api/resume", body)[0] == 400
    assert api.call("POST", "/api/forget", {"minutes": 10 ** 400})[0] == 200
    assert api.store.deleted == [0]
    assert api.call("GET", "/api/state")[0] == 200


def test_resume_only_uses_what_was_recorded(api, opened, tmp_path):
    api.store.metas[1] = {"files": [str(tmp_path / "a.txt")], "folders": [str(tmp_path)],
                          "tabs": [{"url": "https://example.com/x"}]}
    body = {"id": 1, "files": ["C:\\Windows\\System32\\calc.exe"], "urls": ["https://evil"]}
    status, _, content = api.call("POST", "/api/resume", body)
    assert status == 200
    assert opened == [str(tmp_path / "a.txt"), str(tmp_path)]
    assert json.loads(content) == {"opened": opened, "urls": ["https://example.com/x"]}
    assert api.call("GET", "/api/resume?id=1")[0] == 404
    assert api.call("POST", "/api/resume", {"id": 2})[0] == 404


def test_resume_survives_damaged_records(api, opened, tmp_path):
    good = str(tmp_path / "a.txt")
    api.store.metas[1] = {"files": ["", "a.txt", ".", 5, None, good], "folders": "C:\\",
                          "tabs": [None, 3, "x", {}, {"url": 7}, {"url": "file:///etc/passwd"},
                                   {"url": "http:api/state"}]}
    api.store.metas[2] = {"files": None, "folders": None, "tabs": None}
    for ident, expected in ((1, [good]), (2, [])):
        status, _, content = api.call("POST", "/api/resume", {"id": ident})
        assert status == 200
        assert json.loads(content) == {"opened": expected, "urls": []}
        assert api.call("GET", f"/api/moment?id={ident}")[0] == 200
    assert opened == [good]


def test_one_unopenable_path_does_not_stop_the_rest(api, monkeypatch, tmp_path):
    def open_path(path):
        if "bad" in path:
            raise ValueError("embedded null character")
        return True

    monkeypatch.setattr(desktop, "open_path", open_path)
    files = [os.path.join(str(tmp_path), name) for name in ("bad", "good")]
    api.store.metas[1] = {"files": files}
    status, _, content = api.call("POST", "/api/resume", {"id": 1})
    assert status == 200 and json.loads(content)["opened"] == files[1:]


def test_resume_plan_keeps_web_links():
    urls = ["http://127.0.0.1:3000/a", "https://example.com/?q=1"]
    assert resume_plan({"tabs": [{"url": u} for u in urls]})["urls"] == urls
