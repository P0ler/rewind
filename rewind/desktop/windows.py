"""Windows backend (used for development and testing)."""
import ctypes
import os
from ctypes import wintypes
from pathlib import Path

from .common import RUNS_ON_WINDOWS, SAFE_SUFFIXES, process_info

user32 = ctypes.windll.user32
user32.GetForegroundWindow.restype = wintypes.HWND
dwmapi = ctypes.windll.dwmapi
ENUM_PROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
DWMWA_CLOAKED = 14


def _describe(hwnd):
    """Return (title, process id) of a window."""
    buf = ctypes.create_unicode_buffer(512)
    user32.GetWindowTextW(hwnd, buf, 512)
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return buf.value, pid.value


def active_window():
    """Return {'title', 'app', 'files'} for the focused window."""
    title, pid = _describe(user32.GetForegroundWindow())
    app, files = process_info(pid)
    return {"title": title, "app": app, "files": files}


def _on_screen(hwnd) -> bool:
    if not user32.IsWindowVisible(hwnd) or user32.IsIconic(hwnd):
        return False
    # Cloaked: on another virtual desktop, or a suspended store app.
    cloaked = wintypes.DWORD()
    dwmapi.DwmGetWindowAttribute(wintypes.HWND(hwnd), DWMWA_CLOAKED,
                                 ctypes.byref(cloaked), ctypes.sizeof(cloaked))
    return not cloaked.value


def visible_windows():
    """Return [{'title', 'app'}] for every window that is shown.

    Windows covered by other windows are included: better to skip too much.
    """
    handles = []

    def collect(hwnd, _):
        handles.append(hwnd)
        return True

    if not user32.EnumWindows(ENUM_PROC(collect), 0):
        raise OSError("EnumWindows failed")
    apps, windows = {}, []
    for hwnd in filter(_on_screen, handles):
        title, pid = _describe(hwnd)
        if pid not in apps:
            apps[pid] = process_info(pid)[0]
        windows.append({"title": title, "app": apps[pid]})
    return windows


def open_items():
    """Folders currently open in File Explorer."""
    try:
        import win32com.client
        import pythoncom
        pythoncom.CoInitialize()
        folders = []
        for window in win32com.client.Dispatch("Shell.Application").Windows():
            try:
                path = window.Document.Folder.Self.Path
            except Exception:
                continue
            if os.path.isdir(path):
                folders.append(path)
        return {"folders": sorted(set(folders))}
    except Exception:
        return {"folders": []}


def open_path(path: str) -> bool:
    p = Path(path)
    if str(p).startswith("\\\\"):
        return False  # never touch network shares
    suffix = p.suffix.lower()
    if p.is_dir() or (p.is_file() and suffix in SAFE_SUFFIXES - RUNS_ON_WINDOWS):
        # A trailing separator stops "foo" from launching a sibling foo.exe or foo.bat.
        os.startfile(os.path.join(str(p), "") if p.is_dir() else str(p))
        return True
    return False


def idle_seconds() -> float:
    class LASTINPUTINFO(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]

    info = LASTINPUTINFO(ctypes.sizeof(LASTINPUTINFO), 0)
    user32.GetLastInputInfo(ctypes.byref(info))
    ticks = ctypes.windll.kernel32.GetTickCount()
    return ((ticks - info.dwTime) & 0xFFFFFFFF) / 1000
