"""Command line. Recording, the hotkey, the browser and the keyring are all faked."""
import io
import json
import shutil
import subprocess
import sys
import tempfile
import threading
import urllib.error
from http.server import BaseHTTPRequestHandler
from pathlib import Path

import pytest

from rewind import __main__ as cli
from rewind import demo
from rewind.server import Server, token_for


class FakeRecorder:
    last = None

    def __init__(self, store, cfg, use_visual=True):
        self.store, self.paused, self.error = store, False, ""
        self.started = self.stopped = False
        FakeRecorder.last = self

    def start(self):
        self.started = True

    def stop(self):
        self.stopped = True

    def toggle(self):
        self.paused = not self.paused
        return self.paused


@pytest.fixture(autouse=True)
def env(tmp_path, monkeypatch):
    home, temp = tmp_path / "home", tmp_path / "temp"
    temp.mkdir()
    monkeypatch.setenv("REWIND_HOME", str(home))
    monkeypatch.setattr(tempfile, "tempdir", str(temp))
    FakeRecorder.last = None
    monkeypatch.setattr(cli, "Recorder", FakeRecorder)
    monkeypatch.setattr(cli, "hotkey", lambda recorder: None)
    monkeypatch.setattr(cli, "notify", lambda message: None)
    monkeypatch.setattr(cli.shutil, "which", lambda name: None)
    monkeypatch.setattr(cli.webbrowser, "open", lambda link: None)
    monkeypatch.setattr(demo, "fill", lambda store, visual_on=True: None)
    # start must never reach the real keyring
    home.mkdir()
    (home / "key").write_text("A" * 43 + "=")
    return home, temp


def run(monkeypatch, *args):
    monkeypatch.setattr(sys, "argv", ["rewind", *args])
    cli.main()


def stop_at_once(monkeypatch, during=lambda server: None):
    def serve(server, *args):
        during(server)
        raise KeyboardInterrupt
    monkeypatch.setattr(Server, "serve_forever", serve)


def busy_server():
    return Server(("127.0.0.1", 0), BaseHTTPRequestHandler)


def test_token(env, monkeypatch, capsys):
    home, _ = env
    (home / "config.json").write_text("{broken")
    run(monkeypatch, "token")
    assert capsys.readouterr().out.strip() == token_for(home)


def test_damaged_config_is_explained(env, monkeypatch):
    (env[0] / "config.json").write_text("{broken")
    with pytest.raises(SystemExit, match="config.json"):
        run(monkeypatch, "start", "--port", "0")


def test_bad_port(monkeypatch):
    with pytest.raises(SystemExit) as info:
        run(monkeypatch, "start", "--port", "70000")
    assert info.value.code == 2


def test_start_shuts_down_cleanly(env, monkeypatch):
    home, _ = env
    seen = {}
    stop_at_once(monkeypatch, lambda server: seen.update(
        file=int((home / "port").read_text()), real=server.server_port))
    run(monkeypatch, "start", "--port", "0", "--no-browser")
    assert seen["file"] == seen["real"]
    assert FakeRecorder.last.started and FakeRecorder.last.stopped
    assert not (home / "port").exists()
    with pytest.raises(Exception, match="closed"):
        FakeRecorder.last.store.db.execute("SELECT 1")
    cli.lock_folder(home).close()  # released


def test_second_instance(env, monkeypatch):
    def again(server):
        with pytest.raises(SystemExit, match="already running"):
            run(monkeypatch, "start", "--port", "0", "--no-browser")
        assert cli.running_port(env[0]) == server.server_port
    stop_at_once(monkeypatch, again)
    run(monkeypatch, "start", "--port", "0", "--no-browser")


def test_port_busy(env, monkeypatch):
    other = busy_server()
    try:
        with pytest.raises(SystemExit, match="is busy"):
            run(monkeypatch, "start", "--port", str(other.server_port))
    finally:
        other.server_close()
    assert not FakeRecorder.last.started
    cli.lock_folder(env[0]).close()


def test_demo_is_removed(env, monkeypatch):
    _, temp = env
    seen = []
    stop_at_once(monkeypatch, lambda server: seen.extend(temp.glob("rewind-demo-*")))
    run(monkeypatch, "demo", "--port", "0", "--no-browser")
    assert len(seen) == 1 and not list(temp.iterdir())
    assert FakeRecorder.last.paused and not FakeRecorder.last.started


@pytest.mark.parametrize("failure", [KeyboardInterrupt, ValueError])
def test_demo_is_removed_when_fill_stops(env, monkeypatch, failure):
    def fill(store, visual_on=True):
        store.add(b"jpeg", {})
        raise failure
    monkeypatch.setattr(demo, "fill", fill)
    if failure is ValueError:
        with pytest.raises(ValueError):
            run(monkeypatch, "demo", "--port", "0")
    else:
        run(monkeypatch, "demo", "--port", "0")
    assert not list(env[1].iterdir())


def test_demo_with_busy_port_leaves_nothing(env, monkeypatch):
    other = busy_server()
    monkeypatch.setattr(demo, "fill", lambda *a, **k: pytest.fail("filled first"))
    try:
        with pytest.raises(SystemExit, match="is busy"):
            run(monkeypatch, "demo", "--port", str(other.server_port))
    finally:
        other.server_close()
    assert not list(env[1].iterdir())


def test_leftover_demos_are_swept_but_not_running_ones(env):
    _, temp = env
    dead, live = temp / "rewind-demo-dead", temp / "rewind-demo-live"
    for folder in (dead, live):
        folder.mkdir()
    (dead / "lock").touch()
    handle = cli.lock_folder(live)
    try:
        cli.sweep_demos()
        assert not dead.exists() and live.exists()
    finally:
        handle.close()


def test_pause_and_open_find_the_custom_port(env, monkeypatch, capsys):
    home, _ = env
    monkeypatch.setenv("HTTP_PROXY", "http://127.0.0.1:1")  # must be ignored
    opened = []
    monkeypatch.setattr(cli.webbrowser, "open", opened.append)
    real = Server.serve_forever

    def serve(server, *args):
        thread = threading.Thread(target=real, args=(server,), daemon=True)
        thread.start()
        try:
            run(monkeypatch, "pause")
            run(monkeypatch, "open")
        finally:
            server.shutdown()
            thread.join()

    monkeypatch.setattr(Server, "serve_forever", serve)
    run(monkeypatch, "start", "--port", "0", "--no-browser")
    assert "paused" in capsys.readouterr().out
    assert len(opened) == 1 and token_for(home) in opened[0]


@pytest.mark.parametrize("command", ["pause", "open"])
def test_not_running(env, monkeypatch, command):
    (env[0] / "port").write_text("1")  # left over, must not be used
    ports = []

    def control(cmd, folder, port):
        ports.append(port)
        raise ConnectionRefusedError

    monkeypatch.setattr(cli, "control", control)
    with pytest.raises(SystemExit, match="not running"):
        run(monkeypatch, command)
    assert ports == []  # an unknown listener must never receive the token


@pytest.mark.parametrize("error, message", [
    (urllib.error.HTTPError("u", 403, "no", {}, io.BytesIO()), "other data"),
    (urllib.error.HTTPError("u", 404, "no", {}, io.BytesIO()), "not running"),
    (json.JSONDecodeError("x", "", 0), "not running"),
    (cli.http.client.BadStatusLine("x"), "not running"),
])
def test_something_else_on_the_port(monkeypatch, error, message):
    def control(*args):
        raise error

    monkeypatch.setattr(cli, "control", control)
    monkeypatch.setattr(cli, "running_port", lambda folder: 8737)
    with pytest.raises(SystemExit, match=message):
        run(monkeypatch, "open")


@pytest.mark.skipif(sys.platform != "win32", reason="batch file")
def test_cmd_keeps_the_callers_folder(tmp_path):
    copy = tmp_path / "app"
    copy.mkdir()
    shutil.copy(Path(__file__).parent.parent / "rewind.cmd", copy)
    out = subprocess.run(["cmd", "/c", "call", str(copy / "rewind.cmd"), "&", "cd"],
                         cwd=tmp_path, capture_output=True, text=True, timeout=30).stdout
    assert ".venv is missing" in out
    assert out.strip().splitlines()[-1].lower() == str(tmp_path).lower()
