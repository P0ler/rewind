"""Desktop backends. Launchers are faked, so nothing is ever opened."""
import json
import os
import sys
import types

import pytest

from rewind.desktop import common, linux

UNSAFE = ("a.py", "b.js", "c.html", "d.sh", "e.desktop")


@pytest.fixture
def launched(monkeypatch):
    calls = []
    monkeypatch.setattr(linux.subprocess, "Popen", lambda cmd, **kw: calls.append(cmd))
    return calls


def test_linux_refuses_scripts(tmp_path, launched):
    for name in UNSAFE:
        (tmp_path / name).write_text("x")
        assert linux.open_path(str(tmp_path / name)) is False
    assert launched == []


def test_linux_opens_documents_and_folders(tmp_path, launched):
    (tmp_path / "a.txt").write_text("x")
    assert linux.open_path(str(tmp_path / "a.txt")) is True
    assert linux.open_path(str(tmp_path)) is True
    assert len(launched) == 2


@pytest.mark.parametrize("path", ["a.txt", ".", "", "//host/share/a.txt",
                                  "\\\\host\\share\\a.txt"])
def test_linux_refuses_relative_and_unc(tmp_path, monkeypatch, launched, path):
    (tmp_path / "a.txt").write_text("x")
    monkeypatch.chdir(tmp_path)
    assert linux.open_path(path) is False
    assert launched == []


def fake_sway(monkeypatch, tree):
    out = json.dumps(tree)
    monkeypatch.setattr(linux, "_run", lambda *cmd: out if cmd[0] == "swaymsg" else "")


def test_sway_finds_focused_floating_window(monkeypatch):
    window = {"focused": True, "name": "notes", "pid": 42}
    fake_sway(monkeypatch, {"nodes": [{"nodes": [], "floating_nodes": [window]}]})
    assert linux._window() == ("notes", 42)


def test_sway_empty_workspace(monkeypatch):
    fake_sway(monkeypatch, {"nodes": [{"focused": True, "type": "workspace", "name": "1"}]})
    assert linux._window() == ("", 0)


@pytest.mark.parametrize("hidden", [("cwd",), ("cmdline",), ("cwd", "cmdline")])
def test_access_denied_keeps_app_name(tmp_path, monkeypatch, hidden):
    # Stand-in module, so this runs with or without psutil installed.
    psutil = types.ModuleType("psutil")
    psutil.Error = type("Error", (Exception,), {})
    psutil.AccessDenied = type("AccessDenied", (psutil.Error,), {})
    monkeypatch.setitem(sys.modules, "psutil", psutil)
    doc = tmp_path / "a.txt"
    doc.write_text("x")

    class FakeProcess:
        def __init__(self, pid):
            pass

        def name(self):
            return "editor.exe"

        def cwd(self):
            if "cwd" in hidden:
                raise psutil.AccessDenied()
            return str(tmp_path)

        def cmdline(self):
            if "cmdline" in hidden:
                raise psutil.AccessDenied()
            return ["editor.exe", str(doc), "relative.txt"]

    psutil.Process = FakeProcess
    files = [] if "cmdline" in hidden else [str(doc)]
    assert common.process_info(1) == ("editor", files)


@pytest.mark.skipif(sys.platform != "win32", reason="Windows backend")
def test_windows_folder_gets_trailing_separator(tmp_path, monkeypatch):
    from rewind.desktop import windows
    calls = []
    monkeypatch.setattr(windows.os, "startfile", calls.append)
    (tmp_path / "foo").mkdir()
    (tmp_path / "foo.exe").write_text("x")
    assert windows.open_path(str(tmp_path / "foo")) is True
    assert calls == [str(tmp_path / "foo") + os.sep]
