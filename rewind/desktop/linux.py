"""Linux backend: Hyprland, Sway, KDE (kdotool) or X11 (xdotool)."""
import json
import os
import shutil
import subprocess
from pathlib import Path

from .common import RUNS_ON_WINDOWS, SAFE_SUFFIXES, process_info


def _run(*cmd):
    if not shutil.which(cmd[0]):
        return ""
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=3).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def _focused(node):
    """Depth-first search of a Sway tree for the focused node."""
    if node.get("focused"):
        return node
    for child in node.get("nodes", []) + node.get("floating_nodes", []):
        found = _focused(child)
        if found:
            return found
    return None


def _window():
    """Return (title, pid) of the focused window, or None on an empty workspace."""
    out = _run("hyprctl", "activewindow", "-j")
    if out.startswith("{"):
        data = json.loads(out)
        if not data:
            return None
        return data.get("title", ""), int(data.get("pid", 0))
    out = _run("niri", "msg", "--json", "focused-window")
    if out == "null":
        return None
    if out.startswith("{"):
        data = json.loads(out)
        return data.get("title") or "", int(data.get("pid") or 0)
    out = _run("swaymsg", "-t", "get_tree")
    if out.startswith("{"):
        node = _focused(json.loads(out)) or {}
        if not node.get("pid"):  # an empty workspace is focused
            return "", 0
        return node.get("name") or "", int(node["pid"])
    for tool in ("kdotool", "xdotool"):
        title = _run(tool, "getactivewindow", "getwindowname")
        if title:
            pid = _run(tool, "getactivewindow", "getwindowpid")
            return title, int(pid or 0)
    return "", 0


def active_window():
    window = _window()
    if window is None:  # nothing to check, and nothing wrong either
        return {"title": "", "app": "", "files": [], "empty": True}
    title, pid = window
    app, files = process_info(pid) if pid > 0 else ("", [])
    return {"title": title, "app": app, "files": files}


def _query(*cmd):
    """JSON from a compositor that is running; raises if it gives no answer."""
    return json.loads(_run(*cmd))


def _hyprland():
    shown = set()
    for monitor in _query("hyprctl", "monitors", "-j"):
        shown.add(monitor["activeWorkspace"]["id"])
        shown.add((monitor.get("specialWorkspace") or {}).get("id") or None)
    return [(c.get("title"), c.get("class"), c.get("pid"))
            for c in _query("hyprctl", "clients", "-j")
            if c.get("mapped", True) and not c.get("hidden")
            and (c.get("pinned") or c["workspace"]["id"] in shown)]


def _niri():
    shown = {w["id"] for w in _query("niri", "msg", "--json", "workspaces") if w["is_active"]}
    # niri does not say which columns are scrolled off screen, so all of them count.
    return [(w.get("title"), w.get("app_id"), w.get("pid"))
            for w in _query("niri", "msg", "--json", "windows")
            if w.get("workspace_id") in shown]


def _sway():
    found, nodes = [], [_query("swaymsg", "-t", "get_tree")]
    while nodes:
        node = nodes.pop()
        nodes += node.get("nodes", []) + node.get("floating_nodes", [])
        if node.get("visible") and node.get("pid"):
            app = node.get("app_id") or (node.get("window_properties") or {}).get("class")
            found.append((node.get("name"), app, node["pid"]))
    return found


def visible_windows():
    """Return [{'title', 'app'}] for every window on screen.

    None means this desktop cannot list them (KDE, X11). An exception means a
    desktop that can list them failed to, so the screen must not be recorded.
    """
    for variable, listing in (("HYPRLAND_INSTANCE_SIGNATURE", _hyprland),
                              ("NIRI_SOCKET", _niri), ("SWAYSOCK", _sway)):
        if os.environ.get(variable):
            break
    else:
        return None
    windows = []
    for title, app, pid in listing():
        # Exclusions may name the window class or the program, so keep both.
        process = process_info(pid)[0] if pid and pid > 0 else ""
        windows.append({"title": title or "", "app": " ".join(filter(None, (app, process)))})
    return windows


def open_items():
    """Working folders of running shells."""
    import psutil
    folders = set()
    for proc in psutil.process_iter(["name"]):
        if proc.info["name"] in ("bash", "zsh", "fish"):
            try:
                folders.add(proc.cwd())
            except psutil.Error:
                pass
    return {"folders": sorted(folders - {str(Path.home()), "/"})}


def open_path(path: str) -> bool:
    p = Path(path)
    if path.startswith(("//", "\\\\")) or not p.is_absolute():
        return False  # no network shares, nothing relative to our own folder
    # Scripts and web pages can run code; check a symlink's target too.
    safe = SAFE_SUFFIXES - RUNS_ON_WINDOWS
    if p.is_dir() or (p.is_file() and p.suffix.lower() in safe
                      and p.resolve().suffix.lower() in safe):
        subprocess.Popen(["xdg-open", str(p)])
        return True
    return False


def idle_seconds() -> float:
    out = _run("xprintidle")
    return int(out) / 1000 if out.isdigit() else 0
