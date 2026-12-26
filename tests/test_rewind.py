import json
import threading
import urllib.error
import urllib.request

import pytest

from rewind import config, desktop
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
