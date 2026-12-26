import json
import os
import socket
import threading
import time
import urllib.error
import urllib.request

import pytest

from rewind import config, desktop
from rewind import server as web
from rewind.server import make_server, token_for
from rewind.store import Store


@pytest.fixture
def store(tmp_path, monkeypatch):
    # Use a file key so tests never touch the real keyring.
    (tmp_path / "key").write_text("A" * 43 + "=")
    return Store(tmp_path)


def add(store, text, ts, **extra):
    return store.add(b"jpegbytes-" + text.encode(), {"text": text, **extra}, ts=ts)


def test_nothing_is_stored_in_plain_text(store):
    add(store, "topsecretword", 100, title="hiddentitle")
    for path in store.dir.rglob("*"):
        if path.is_file():
            data = path.read_bytes()
            assert b"topsecretword" not in data and b"hiddentitle" not in data


def test_search_and_image(store):
    first = add(store, "blue revenue graph", 100)
    second = add(store, "pasta recipe", 200)
    assert store.search("GRAPH revenue") == [(first, 100)]
    assert store.search("") == []
    assert store.image(second) == b"jpegbytes-pasta recipe"


def test_delete_removes_images(store):
    old = add(store, "old", 100)
    new = add(store, "new", 200)
    assert store.delete(until=150) == 1
    assert store.image(old) is None and store.meta(old) is None
    assert store.image(new)


def test_exclusions():
    cfg = dict(config.DEFAULTS)
    assert config.excluded(cfg, "Bitwarden - Vault")
    assert config.excluded(cfg, "New Incognito Tab")
    assert not config.excluded(cfg, "main.py - Editor")


def test_resume_refuses_programs(tmp_path):
    for name in ("a.exe", "b.bat", "c.ps1", "d.lnk"):
        (tmp_path / name).write_text("x")
        assert desktop.open_path(str(tmp_path / name)) is False


def test_server_auth_and_resume(store):
    moment = add(store, "hello", 100, tabs=[{"url": "https://example.com"},
                                            {"url": "javascript:alert(1)"}])

    class FakeRecorder:
        paused, error, tabs = False, "", None

    server = make_server(store, FakeRecorder(), dict(config.DEFAULTS), port=0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_port}"

    def get(path, **headers):
        with urllib.request.urlopen(urllib.request.Request(base + path, headers=headers)) as r:
            return r.read()

    token = token_for(store.dir)
    for headers in ({}, {"X-Token": "wrong"}, {"X-Token": token, "Host": "evil.example"}):
        with pytest.raises(urllib.error.HTTPError) as err:
            get("/api/state", **headers)
        assert err.value.code == 403
    data = json.loads(get(f"/api/moment?id={moment}", **{"X-Token": token}))
    assert data["resume"]["urls"] == ["https://example.com"]
    server.shutdown()
    server.server_close()


class Recorder:
    paused, error, tabs, private_tab = False, "", None, False


@pytest.fixture
def live(store):
    recorder = Recorder()
    server = make_server(store, recorder, dict(config.DEFAULTS), port=0)
    threading.Thread(target=server.serve_forever, daemon=True).start()

    def call(path, body=None):
        data = body if isinstance(body, (bytes, type(None))) else json.dumps(body).encode()
        request = urllib.request.Request(
            f"http://127.0.0.1:{server.server_port}{path}", data,
            {"X-Token": token_for(store.dir)})
        try:
            with urllib.request.urlopen(request, timeout=5) as r:
                return r.status
        except urllib.error.HTTPError as err:
            return err.code

    yield call, recorder, server
    server.shutdown()
    server.server_close()


def report(ident, **extra):
    return {"id": ident, "focused": True, "private": False, "incognito_allowed": True,
            "tabs": [{"url": "https://example.com", "title": ident, "active": True}], **extra}


def test_bad_requests(live):
    call = live[0]
    for ident in ("", "x", "-1", "%C2%B2", "9" * 40):
        assert call(f"/api/moment?id={ident}") == 400
        assert call(f"/api/image?id={ident}") == 400
    for body in ({}, {"id": "x"}, {"id": 1.5}, {"id": True}, {"id": 2 ** 70}):
        assert call("/api/resume", body) == 400
    for minutes in (None, "5", -1, 0, True, float("nan"), float("inf")):
        assert call("/api/forget", {"minutes": minutes}) == 400
    for body in (b"[1]", b"null", b"{", b"[" * 100000):
        assert call("/api/pause", body) == 400
    for body in ({"id": []}, {"tabs": 5}, {"private": "no"}):
        assert call("/api/tabs", body) == 400
    assert call("/api/tabs", {"tabs": [1, {"url": 2}, {"url": "http://["}]}) == 200


def test_private_browser_blocks_until_it_expires(live, monkeypatch):
    call, recorder, server = live
    call("/api/tabs", report("a", private=True))
    call("/api/tabs", report("b"))
    assert recorder.private_tab
    assert [t["title"] for t in recorder.tabs["urls"]] == ["b"]
    later = time.time() + web.RECENT + 1
    monkeypatch.setattr(web.time, "time", lambda: later)
    server.browsers.expire()
    assert not recorder.private_tab


def test_browser_without_incognito_access_blocks(live):
    call, recorder, _ = live
    call("/api/tabs", report("a", incognito_allowed=False))
    assert recorder.private_tab and recorder.error == web.NO_INCOGNITO
    call("/api/tabs", report("a", incognito_allowed=False, focused=False))
    assert recorder.private_tab  # still open, so still blocked even when unfocused
    call("/api/tabs", report("a", focused=False))  # access turned on
    assert not recorder.private_tab and recorder.error == ""


def test_port_cannot_be_shared(live, store):
    server = live[2]
    with pytest.raises(OSError):
        make_server(store, Recorder(), dict(config.DEFAULTS), port=server.server_port)
    with socket.socket() as other:
        other.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        with pytest.raises(OSError):
            other.bind(("127.0.0.1", server.server_port))


@pytest.mark.skipif(os.name == "nt", reason="POSIX permissions")
def test_folder_and_token_are_private(tmp_path):
    token_for(tmp_path / "data")
    assert (tmp_path / "data").stat().st_mode & 0o777 == 0o700
    assert (tmp_path / "data" / "token").stat().st_mode & 0o777 == 0o600
