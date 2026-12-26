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


def fake_compositor(monkeypatch, variable, replies):
    """Pretend one compositor is running and answers with the given data."""
    for name in ("HYPRLAND_INSTANCE_SIGNATURE", "NIRI_SOCKET", "SWAYSOCK"):
        monkeypatch.delenv(name, raising=False)
    if variable:
        monkeypatch.setenv(variable, "x")
    monkeypatch.setattr(linux, "_run",
                        lambda *cmd: json.dumps(replies[cmd[-1 if cmd[0] != "hyprctl" else 1]]))
    monkeypatch.setattr(linux, "process_info", lambda pid: (f"proc{pid}", []))


def client(title, workspace, **extra):
    return {"title": title, "class": "c", "pid": 1, "workspace": {"id": workspace}, **extra}


def titles(windows):
    return sorted(w["title"] for w in windows)


def test_hyprland_lists_windows_on_active_workspaces(monkeypatch):
    fake_compositor(monkeypatch, "HYPRLAND_INSTANCE_SIGNATURE", {
        "monitors": [{"activeWorkspace": {"id": 1}, "specialWorkspace": {"id": 0}},
                     {"activeWorkspace": {"id": 3}, "specialWorkspace": {"id": -98}}],
        "clients": [client("a", 1), client("b", 2), client("c", 3), client("scratch", -98),
                    client("pinned", 2, pinned=True), client("tabbed", 1, hidden=True),
                    client("unmapped", 1, mapped=False)],
    })
    windows = linux.visible_windows()
    assert titles(windows) == ["a", "c", "pinned", "scratch"]
    assert windows[0]["app"] == "c proc1"


def test_niri_lists_windows_on_active_workspaces(monkeypatch):
    fake_compositor(monkeypatch, "NIRI_SOCKET", {
        "workspaces": [{"id": 1, "is_active": True}, {"id": 2, "is_active": False}],
        "windows": [{"title": "a", "app_id": "kitty", "pid": 5, "workspace_id": 1},
                    {"title": "b", "app_id": "kitty", "pid": 6, "workspace_id": 2}],
    })
    assert linux.visible_windows() == [{"title": "a", "app": "kitty proc5"}]


def test_sway_lists_visible_windows(monkeypatch):
    fake_compositor(monkeypatch, "SWAYSOCK", {"get_tree": {"nodes": [{
        "nodes": [{"name": "a", "app_id": "foot", "pid": 2, "visible": True},
                  {"name": "away", "app_id": "foot", "pid": 3, "visible": False}],
        "floating_nodes": [{"name": "x", "pid": 4, "visible": True,
                            "window_properties": {"class": "XTerm"}}],
    }]}})
    assert sorted(linux.visible_windows(), key=lambda w: w["title"]) == [
        {"title": "a", "app": "foot proc2"}, {"title": "x", "app": "XTerm proc4"}]


def test_unsupported_desktop_cannot_list_windows(monkeypatch):
    fake_compositor(monkeypatch, None, {})
    assert linux.visible_windows() is None


@pytest.mark.parametrize("variable",
                         ["HYPRLAND_INSTANCE_SIGNATURE", "NIRI_SOCKET", "SWAYSOCK"])
def test_silent_compositor_raises(monkeypatch, variable):
    fake_compositor(monkeypatch, variable, {})
    monkeypatch.setattr(linux, "_run", lambda *cmd: "")
    with pytest.raises(ValueError):
        linux.visible_windows()


@pytest.mark.skipif(sys.platform != "win32", reason="Windows backend")
def test_windows_lists_only_shown_windows(monkeypatch):
    from rewind.desktop import windows
    # handle: (title, visible, minimised, cloaked)
    desktop = {1: ("a", True, False, 0), 2: ("hidden", False, False, 0),
               3: ("minimised", True, True, 0), 4: ("elsewhere", True, False, 2),
               5: ("b", True, False, 0)}

    def enum(callback, param):
        for hwnd in desktop:
            callback(hwnd, param)
        return 1

    def cloaked(hwnd, attribute, out, size):
        out._obj.value = desktop[hwnd.value][3]
        return 0

    monkeypatch.setattr(windows, "user32", types.SimpleNamespace(
        EnumWindows=enum, IsWindowVisible=lambda h: desktop[h][1],
        IsIconic=lambda h: desktop[h][2]))
    monkeypatch.setattr(windows, "dwmapi",
                        types.SimpleNamespace(DwmGetWindowAttribute=cloaked))
    monkeypatch.setattr(windows, "_describe", lambda h: (desktop[h][0], 7))
    monkeypatch.setattr(windows, "process_info", lambda pid: ("editor", []))
    assert windows.visible_windows() == [{"title": "a", "app": "editor"},
                                         {"title": "b", "app": "editor"}]
    windows.user32.EnumWindows = lambda callback, param: 0
    with pytest.raises(OSError):
        windows.visible_windows()


@pytest.mark.parametrize("tool, reply", [("hyprctl", "{}"), ("niri", "null")])
def test_empty_workspace_is_marked(monkeypatch, tool, reply):
    monkeypatch.setattr(linux, "_run", lambda *cmd: reply if cmd[0] == tool else "")
    assert linux.active_window() == {"title": "", "app": "", "files": [], "empty": True}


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
