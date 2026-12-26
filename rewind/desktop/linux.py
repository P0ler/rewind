"""Linux backend: Hyprland, KDE (kdotool) or X11 (xdotool)."""
import json
import shutil
import subprocess
from pathlib import Path

from .common import SAFE_SUFFIXES, process_info


def _run(*cmd):
    if not shutil.which(cmd[0]):
        return ""
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=3).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def _window():
    out = _run("hyprctl", "activewindow", "-j")
    if out.startswith("{"):
        data = json.loads(out)
        return data.get("title", ""), int(data.get("pid", 0))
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
    if p.is_dir() or (p.is_file() and p.suffix.lower() in SAFE_SUFFIXES):
        subprocess.Popen(["xdg-open", str(p)])
        return True
    return False


def idle_seconds() -> float:
    out = _run("xprintidle")
    return int(out) / 1000 if out.isdigit() else 0
