"""Linux backend: Hyprland, niri, Sway, KDE (kdotool) or X11 (xdotool)."""
import json
import os
import re
import shutil
import socket
import struct
import subprocess
import threading
import time
from pathlib import Path

from .common import RUNS_ON_WINDOWS, SAFE_SUFFIXES, process_info


def _run(*cmd):
    if not shutil.which(cmd[0]):
        return ""
    try:
        done = subprocess.run(cmd, capture_output=True, encoding="utf-8",
                              errors="replace", timeout=3)
    except (OSError, subprocess.SubprocessError):
        return ""
    return done.stdout.strip() if done.returncode == 0 else ""


def _focused(node):
    """Depth-first search of a Sway tree for the focused node."""
    if node.get("focused"):
        return node
    for child in node.get("nodes", []) + node.get("floating_nodes", []):
        found = _focused(child)
        if found:
            return found
    return None


class _NoWindow(tuple):
    """("", 0) from a workspace known to be empty."""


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
        if not node.get("pid"):  # not a window
            empty = (node.get("type") == "workspace"
                     and not node.get("nodes") and not node.get("floating_nodes"))
            return _NoWindow(("", 0)) if empty else ("", 0)
        return node.get("name") or "", int(node["pid"])
    for tool in ("kdotool", "xdotool"):
        title = _run(tool, "getactivewindow", "getwindowname")
        pid = _run(tool, "getactivewindow", "getwindowpid")
        pid = int(pid) if pid.isdigit() else 0
        if title or pid:  # a window may have an empty title
            return title, pid
    return "", 0


LOCKERS = {"hyprlock", "swaylock", "gtklock"}


def _screen_hidden():
    """True on a lock screen, or in niri's overview, which shows other workspaces."""
    import psutil
    if any(p.info["name"] in LOCKERS for p in psutil.process_iter(["name"])):
        return True
    if os.environ.get("NIRI_SOCKET"):
        out = _run("niri", "msg", "--json", "overview-state")
        return out.startswith("{") and bool(json.loads(out).get("is_open"))
    return False


def active_window():
    window = None if _screen_hidden() else _window()
    if window is None or isinstance(window, _NoWindow):  # nothing to check, and nothing wrong either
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


def _connect(display):
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        sock.settimeout(3)
        # An absolute display name replaces the runtime directory.
        sock.connect(os.path.join(os.environ.get("XDG_RUNTIME_DIR", ""), display))
    except OSError:
        sock.close()
        raise
    return sock


def _string(text):
    data = text.encode() + b"\0"
    return struct.pack("=I", len(data)) + data + b"\0" * (-len(data) % 4)


class _WaylandIdle:
    """Watches ext-idle-notify-v1 (Hyprland, niri, Sway, KDE; not GNOME).

    Speaks the Wayland wire protocol directly, so no package is needed.
    """
    TIMEOUT_MS = 1000
    REGISTRY, CALLBACK, NOTIFIER, SEAT, NOTIFICATION = 2, 3, 4, 5, 6

    def __init__(self, display):
        self.since = None  # time.monotonic() when input stopped
        self.alive = True
        self.buffer = b""
        self.sock = _connect(display)
        try:
            self.supported = self._setup()
        except (OSError, struct.error, UnicodeDecodeError):
            self.sock.close()
            raise
        if not self.supported:
            self.sock.close()
            return
        self.sock.settimeout(None)
        self.thread = threading.Thread(target=self._listen, daemon=True)
        self.thread.start()

    def _send(self, obj, opcode, payload):
        self.sock.sendall(struct.pack("=II", obj, (8 + len(payload)) << 16 | opcode) + payload)

    def _receive(self):
        """Return the next event as (object id, opcode, payload)."""
        while True:
            if len(self.buffer) >= 8:
                obj, word = struct.unpack_from("=II", self.buffer)
                size = word >> 16
                if size < 8:
                    raise OSError("bad Wayland message")
                if len(self.buffer) >= size:
                    payload, self.buffer = self.buffer[8:size], self.buffer[size:]
                    return obj, word & 0xffff, payload
            data = self.sock.recv(4096)
            if not data:
                raise OSError("Wayland connection closed")
            self.buffer += data

    def _setup(self):
        self._send(1, 1, struct.pack("=I", self.REGISTRY))  # wl_display.get_registry
        self._send(1, 0, struct.pack("=I", self.CALLBACK))  # wl_display.sync
        found = {}
        while True:
            obj, opcode, payload = self._receive()
            if obj == self.CALLBACK:
                break
            if obj == 1 and opcode == 0:
                raise OSError("Wayland protocol error")
            if obj == self.REGISTRY and opcode == 0:  # global
                name, length = struct.unpack_from("=II", payload)
                interface = payload[8:8 + length - 1].decode()
                version = struct.unpack_from("=I", payload, 8 + length + (-length % 4))[0]
                found.setdefault(interface, (name, version))
        if "ext_idle_notifier_v1" not in found or "wl_seat" not in found:
            return False
        version = min(found["ext_idle_notifier_v1"][1], 2)
        for interface, obj, bound in (("ext_idle_notifier_v1", self.NOTIFIER, version),
                                      ("wl_seat", self.SEAT, 1)):
            self._send(self.REGISTRY, 0, struct.pack("=I", found[interface][0])
                       + _string(interface) + struct.pack("=II", bound, obj))
        # Version 2 can ignore idle inhibitors, matching Windows and xprintidle.
        self._send(self.NOTIFIER, 2 if version >= 2 else 1,
                   struct.pack("=III", self.NOTIFICATION, self.TIMEOUT_MS, self.SEAT))
        return True

    def _listen(self):
        try:
            while True:
                obj, opcode, _ = self._receive()
                if obj == 1 and opcode == 0:
                    break
                if obj == self.NOTIFICATION:  # 0 is idled, 1 is resumed
                    self.since = (time.monotonic() - self.TIMEOUT_MS / 1000
                                  if opcode == 0 else None)
        except OSError:
            pass
        self.alive = False
        self.sock.close()

    def seconds(self):
        since = self.since
        return 0 if since is None else time.monotonic() - since


_watcher = None


def _wayland_idle(display):
    """Seconds without input, or None if the compositor cannot tell us this way."""
    global _watcher
    if _watcher is None or not _watcher.alive:
        try:
            watcher = _WaylandIdle(display)
        except (OSError, struct.error, UnicodeDecodeError):
            return None
        if not watcher.supported:
            return None
        _watcher = watcher
    return _watcher.seconds()


def idle_seconds() -> float:
    display = os.environ.get("WAYLAND_DISPLAY")
    if not display:
        out = _run("xprintidle")
        return int(out) / 1000 if out.isdigit() else 0
    # xprintidle only sees XWayland's input, so it is never asked on Wayland.
    seconds = _wayland_idle(display)
    if seconds is not None:
        return seconds
    out = _run("gdbus", "call", "--session", "--dest", "org.gnome.Mutter.IdleMonitor",
               "--object-path", "/org/gnome/Mutter/IdleMonitor/Core",
               "--method", "org.gnome.Mutter.IdleMonitor.GetIdletime")
    found = re.fullmatch(r"\(uint64 (\d+),\)", out)  # milliseconds
    return int(found[1]) / 1000 if found else 0
