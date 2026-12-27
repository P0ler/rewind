"""Linux window lookup and idle detection, with mocked tools and compositor."""
import json
import queue
import struct
import types

import pytest

from rewind.desktop import linux


def fake_run(monkeypatch, replies):
    calls = []

    def run(*cmd):
        calls.append(cmd)
        return replies.get((cmd[0], cmd[-1]), "")

    monkeypatch.setattr(linux, "_run", run)
    monkeypatch.setattr(linux, "process_info", lambda pid: (f"proc{pid}", []))
    return calls


@pytest.mark.parametrize("code, expected", [(0, "out"), (1, "")])
def test_run_ignores_failed_commands(monkeypatch, code, expected):
    monkeypatch.setattr(linux.shutil, "which", lambda name: name)
    monkeypatch.setattr(linux.subprocess, "run", lambda cmd, **kw:
                        types.SimpleNamespace(stdout="out\n", returncode=code))
    assert linux._run("tool") == expected


@pytest.mark.parametrize("tool", ["kdotool", "xdotool"])
def test_dotool_window(monkeypatch, tool):
    fake_run(monkeypatch, {(tool, "getwindowname"): "notes", (tool, "getwindowpid"): "7"})
    assert linux._window() == ("notes", 7)


def test_dotool_untitled_window_keeps_app(monkeypatch):
    fake_run(monkeypatch, {("xdotool", "getwindowpid"): "7"})
    assert linux.active_window() == {"title": "", "app": "proc7", "files": []}


def test_dotool_window_without_pid(monkeypatch):
    fake_run(monkeypatch, {("xdotool", "getwindowname"): "notes"})
    assert linux._window() == ("notes", 0)


@pytest.mark.parametrize("node, empty", [
    ({"type": "workspace", "nodes": [], "floating_nodes": []}, True),
    ({"type": "workspace", "nodes": [{"pid": 3}]}, False),
    ({"type": "con", "nodes": [{"pid": 3}]}, False),
])
def test_sway_marks_only_an_empty_workspace(monkeypatch, node, empty):
    fake_run(monkeypatch, {("swaymsg", "get_tree"): json.dumps({**node, "focused": True})})
    assert linux.active_window().get("empty", False) is empty


def message(obj, opcode, payload=b""):
    return struct.pack("=II", obj, (8 + len(payload)) << 16 | opcode) + payload


def announce(name, interface, version):
    return message(2, 0, struct.pack("=I", name) + linux._string(interface)
                   + struct.pack("=I", version))


class FakeSocket:
    def __init__(self, *chunks):
        self.incoming = queue.Queue()
        self.sent = b""
        self.closed = False
        for chunk in chunks:
            self.incoming.put(chunk)

    def recv(self, size):
        return self.incoming.get(timeout=5)

    def sendall(self, data):
        self.sent += data

    def settimeout(self, value):
        pass

    def close(self):
        self.closed = True


def compositor(*interfaces):
    hello = b"".join(announce(i + 10, name, version)
                     for i, (name, version) in enumerate(interfaces))
    hello += message(3, 0, struct.pack("=I", 0))
    # Split mid-message, as a stream socket may.
    return FakeSocket(hello[:13], hello[13:])


@pytest.fixture
def wayland(monkeypatch):
    monkeypatch.setenv("WAYLAND_DISPLAY", "wayland-1")
    monkeypatch.setattr(linux, "_watcher", None)
    clock = [100.0]
    monkeypatch.setattr(linux.time, "monotonic", lambda: clock[0])
    return clock


def finish(sock):
    """Close the fake connection and wait for every event to be handled."""
    sock.incoming.put(b"")
    linux._watcher.thread.join(5)


@pytest.mark.parametrize("version, opcode", [(1, 1), (2, 2), (3, 2)])
def test_wayland_requests_input_idle(monkeypatch, wayland, version, opcode):
    sock = compositor(("wl_seat", 9), ("ext_idle_notifier_v1", version))
    monkeypatch.setattr(linux, "_connect", lambda display: sock)
    fake_run(monkeypatch, {})
    assert linux.idle_seconds() == 0
    assert sock.sent.endswith(message(4, opcode, struct.pack("=III", 6, 1000, 5)))
    finish(sock)


def test_wayland_idle_then_resumed(monkeypatch, wayland):
    for events, expected in (([0], 201), ([0, 1], 0)):
        monkeypatch.setattr(linux, "_watcher", None)
        wayland[0] = 100.0
        sock = compositor(("wl_seat", 9), ("ext_idle_notifier_v1", 2))
        monkeypatch.setattr(linux, "_connect", lambda display: sock)
        calls = fake_run(monkeypatch, {})
        linux.idle_seconds()
        for event in events:
            sock.incoming.put(message(6, event))
        finish(sock)
        wayland[0] = 300.0
        assert linux._watcher.seconds() == expected
        assert calls == []  # xprintidle is never asked


def test_wayland_reconnects_after_disconnect(monkeypatch, wayland):
    made = []

    def connect(display):
        made.append(compositor(("wl_seat", 9), ("ext_idle_notifier_v1", 2)))
        return made[-1]

    monkeypatch.setattr(linux, "_connect", connect)
    linux.idle_seconds()
    finish(made[0])
    linux.idle_seconds()
    assert len(made) == 2
    finish(made[1])


@pytest.mark.parametrize("reply, seconds", [("(uint64 150000,)", 150), ("", 0)])
def test_gnome_falls_back_to_mutter(monkeypatch, wayland, reply, seconds):
    sock = compositor(("wl_seat", 9))
    monkeypatch.setattr(linux, "_connect", lambda display: sock)
    calls = fake_run(monkeypatch,
                     {("gdbus", "org.gnome.Mutter.IdleMonitor.GetIdletime"): reply})
    assert linux.idle_seconds() == seconds
    assert sock.closed
    assert [c[0] for c in calls] == ["gdbus"]


def test_wayland_unreachable(monkeypatch, wayland):
    def refuse(display):
        raise OSError

    monkeypatch.setattr(linux, "_connect", refuse)
    fake_run(monkeypatch, {})
    assert linux.idle_seconds() == 0


def test_x11_uses_xprintidle(monkeypatch):
    monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)
    fake_run(monkeypatch, {("xprintidle", "xprintidle"): "121500"})
    assert linux.idle_seconds() == 121.5
