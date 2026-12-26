"""Linux backend: Hyprland, Sway, KDE (kdotool) or X11 (xdotool)."""
import json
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
    out = _run("hyprctl", "activewindow", "-j")
    if out.startswith("{"):
        data = json.loads(out)
        return data.get("title", ""), int(data.get("pid", 0))
    out = _run("niri", "msg", "--json", "focused-window")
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
    title, pid = _window()
    app, files = process_info(pid) if pid > 0 else ("", [])
    return {"title": title, "app": app, "files": files}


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
